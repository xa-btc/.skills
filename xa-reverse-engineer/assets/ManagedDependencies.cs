using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using Mono.Cecil;
using Mono.Cecil.Cil;

// Authored metadata projection over Mono.Cecil. This never loads target code.
internal static class ManagedDependencies
{
    private const string Version = "1.0.2";
    private static readonly StringComparer Paths = OperatingSystem.IsWindows() ? StringComparer.OrdinalIgnoreCase : StringComparer.Ordinal;
    private static readonly JsonSerializerOptions Json = new() { WriteIndented = true };
    private const string Boundary = "Exact supplied-metadata matches only. No target execution, ambient assembly probing, runtime binding policy or complete dynamic dependency closure is established. Only the main PE module is inspected; secondary netmodules, type forwarders, inherited-member lookup and runtime substitutions require separate analysis.";

    internal static int Run(string[] args)
    {
        var artifacts = new List<Artifact>();
        try
        {
            var options = Parse(args);
            if (options.Help)
            {
                Console.WriteLine("dependencies --input <assembly.dll> --dependency-root <directory> [--dependency-root <directory> ...] --out <new-report.json>");
                Console.WriteLine("Reads supplied metadata only. Output must be new and outside every input/search tree. Exit 0: complete declared static matches; 1: report committed with unresolved/unsupported metadata; 2: refused or incomplete report.");
                return 0;
            }
            var input = Checked(options.Input!, true);
            if (!File.Exists(input)) throw new ArgumentException("Input must be a file.");
            var roots = options.Roots.Select(path => Checked(path, true)).Distinct(Paths).OrderBy(path => path, Paths).ToArray();
            if (roots.Any(path => !Directory.Exists(path))) throw new ArgumentException("Dependency roots must be directories.");
            var output = Checked(options.Output!, false);
            if (File.Exists(output) || Directory.Exists(output) || Paths.Equals(input, output) || roots.Any(root => Within(output, root)) || Within(output, Path.GetDirectoryName(input)!))
                throw new ArgumentException("Output must be new and outside input and dependency directories.");

            var selected = Enumerate(roots).Append(input).Distinct(Paths).OrderBy(path => path, Paths).ToArray();
            var snapshots = selected.Select(Snapshot.Read).ToList();
            var diagnostics = new List<object>();
            var configs = new List<object>();
            foreach (var snapshot in snapshots)
            {
                if (snapshot.Path.EndsWith(".json", StringComparison.OrdinalIgnoreCase))
                {
                    configs.Add(Config(snapshot, diagnostics));
                    continue;
                }
                try { artifacts.Add(new Artifact(snapshot)); }
                catch (Exception error) when (error is BadImageFormatException or IOException or ArgumentException or InvalidOperationException or NotSupportedException)
                {
                    diagnostics.Add(new { stage = "read-metadata", path = snapshot.Path, sha256 = snapshot.Hash, error_type = error.GetType().Name, status = "unparsed-candidate", boundary = "This candidate may be non-managed or malformed; its metadata is not covered." });
                }
            }
            var primary = artifacts.SingleOrDefault(artifact => Paths.Equals(artifact.Snapshot.Path, input));
            if (primary is null) throw new ArgumentException("Primary input does not have readable managed assembly metadata.");
            var queue = new Queue<Artifact>();
            var visited = new HashSet<string>(StringComparer.Ordinal);
            var edges = new List<object>();
            var members = new List<object>();
            var runtime = new List<object>();
            var counts = new Dictionary<string, int>(StringComparer.Ordinal);
            queue.Enqueue(primary);
            while (queue.TryDequeue(out var source))
            {
                if (!visited.Add(source.Snapshot.Hash)) continue;
                foreach (var reference in source.Module.AssemblyReferences)
                {
                    var resolution = Resolve(reference, artifacts);
                    Count(counts, "assembly_" + resolution.Status);
                    edges.Add(new { source = source.Locator(), reference_token = Token(reference.MetadataToken), requested = Identity(reference), status = resolution.Status, candidates = resolution.Candidates.Select(candidate => candidate.Locator()).ToArray(), explanation = resolution.Explanation });
                    if (resolution.Target is not null) queue.Enqueue(resolution.Target);
                }
                InspectMembers(source, artifacts, members, counts, diagnostics);
                InspectRuntime(source, runtime, diagnostics, counts);
            }
            var partial = diagnostics.Count > 0 || counts.Any(pair => pair.Key is not ("assembly_resolved" or "member_declared") && pair.Value > 0) || runtime.Count > 0;
            var snapshotIdentity = Hash(Encoding.UTF8.GetBytes(JsonSerializer.Serialize(snapshots.Select(snapshot => new { path = snapshot.Path, sha256 = snapshot.Hash, bytes = snapshot.Bytes.LongLength }).ToArray())));
            var report = new
            {
                schema_version = 1,
                tool = "xa-managed-dependencies",
                tool_version = Version,
                created_utc = DateTimeOffset.UtcNow.ToString("O"),
                state = partial ? "partial-static-inventory" : "complete-declared-static-matches",
                boundary = Boundary,
                invocation = args,
                source_snapshot_sha256 = snapshotIdentity,
                search = new { input, explicit_roots = roots, recursive = true, extensions = new[] { ".dll", ".exe", ".deps.json", ".runtimeconfig.json" }, implicit_paths = Array.Empty<string>(), input_included_as_candidate = true, missing_meaning = "No same-name assembly among successfully parsed supplied candidates; unparsed candidates prevent complete absence conclusions." },
                primary = primary.Locator(),
                files = snapshots.Select(snapshot => new { path = snapshot.Path, sha256 = snapshot.Hash, bytes = snapshot.Bytes.LongLength }).ToArray(),
                assemblies = artifacts.Select(artifact => new { artifact = artifact.Locator(), reachable = visited.Contains(artifact.Snapshot.Hash), architecture = artifact.Module.Architecture.ToString(), kind = artifact.Module.Kind.ToString() }).ToArray(),
                assembly_edges = edges,
                member_references = members,
                runtime_dependencies = runtime,
                configuration = configs,
                diagnostics,
                coverage = new { supplied_files = snapshots.Count, parsed_assemblies = artifacts.Count, reachable_assemblies = visited.Count, assembly_edges = edges.Count, member_references = members.Count, runtime_declarations_or_calls = runtime.Count, loader_name_candidates = counts.GetValueOrDefault("runtime_loader_name_candidate"), counters = counts, member_scope = "Direct declarations compared by complete metadata signature and assembly-scoped types; not inherited or forwarded CLR resolution.", runtime_scope = "Native/module declarations and syntactic loader-name candidates; candidate names do not establish framework binding or dynamic loading behavior.", dynamic_closure = "unproven" },
                analyzer = new { binary = OwnIdentity(typeof(ManagedDependencies).Assembly.Location), cecil = OwnIdentity(typeof(ModuleDefinition).Assembly.Location), cecil_assembly_version = typeof(ModuleDefinition).Assembly.GetName().Version?.ToString(), host = Environment.ProcessPath is string host ? OwnIdentity(host) : null }
            };
            // Recheck membership and bytes, including missing/unparsed candidates,
            // before publishing a conclusion about this explicitly supplied universe.
            var current = Enumerate(roots).Append(input).Distinct(Paths).OrderBy(path => path, Paths).ToArray();
            if (!selected.SequenceEqual(current, Paths)) throw new IOException("Supplied dependency universe membership changed during analysis.");
            foreach (var snapshot in snapshots)
                if (!Paths.Equals(Checked(snapshot.Path, true), snapshot.Path) || Hash(File.ReadAllBytes(snapshot.Path)) != snapshot.Hash)
                    throw new IOException("Supplied dependency bytes changed during analysis.");
            Publish(output, JsonSerializer.SerializeToUtf8Bytes(report, Json));
            Console.WriteLine(JsonSerializer.Serialize(new { status = "dependency-report-committed", report = output, sha256 = Hash(File.ReadAllBytes(output)), source_snapshot_sha256 = snapshotIdentity, partial, boundary = Boundary }));
            return partial ? 1 : 0;
        }
        catch (Exception error)
        {
            Console.Error.WriteLine(JsonSerializer.Serialize(new { status = "dependency-report-refused", error_type = error.GetType().Name, error = error is ArgumentException ? error.Message : "Input, metadata or output operation failed; no completed report is established." }));
            return 2;
        }
        finally
        {
            foreach (var artifact in artifacts) artifact.Dispose();
        }
    }

    private static Options Parse(string[] args)
    {
        string? input = null, output = null;
        var roots = new List<string>();
        if (args.Length == 1 && args[0] is "--help" or "-h") return new(null, null, roots, true);
        for (var index = 0; index < args.Length; index += 2)
        {
            if (index + 1 == args.Length) throw new ArgumentException("Every dependency option requires a value.");
            var value = args[index + 1];
            switch (args[index])
            {
                case "--input" when input is null: input = value; break;
                case "--out" when output is null: output = value; break;
                case "--dependency-root": roots.Add(value); break;
                default: throw new ArgumentException("Unknown or repeated singleton dependency option.");
            }
        }
        if (string.IsNullOrWhiteSpace(input) || string.IsNullOrWhiteSpace(output) || roots.Count == 0 || roots.Any(string.IsNullOrWhiteSpace))
            throw new ArgumentException("Explicit --input, --dependency-root and --out are required.");
        return new(input, output, roots, false);
    }

    private static Resolution Resolve(AssemblyNameReference reference, List<Artifact> universe)
    {
        var sameName = universe.Where(candidate => candidate.Assembly.Name.Name == reference.Name).OrderBy(candidate => candidate.Snapshot.Path, Paths).ToArray();
        var exact = sameName.Where(candidate => IdentityKey(candidate.Assembly.Name) == IdentityKey(reference)).ToArray();
        var identities = exact.GroupBy(candidate => candidate.Snapshot.Hash, StringComparer.Ordinal).ToArray();
        if (identities.Length == 1) return new("resolved", exact, identities[0].First(), "One exact metadata identity and byte content; repeated identical files are aliases. This is not a runtime loader decision.");
        if (identities.Length > 1) return new("ambiguous", exact, null, "Multiple different byte contents declare the requested exact identity; no implementation is selected.");
        if (sameName.Length > 0) return new("incompatible", sameName, null, "Supplied assemblies share the simple name but not the complete requested metadata identity; no version unification or redirect is assumed.");
        return new("missing", Array.Empty<Artifact>(), null, "No assembly with the requested simple name was parsed in the explicit supplied universe; see coverage diagnostics before interpreting absence.");
    }

    private static void InspectMembers(Artifact source, List<Artifact> universe, List<object> results, Dictionary<string, int> counts, List<object> diagnostics)
    {
        IEnumerable<MemberReference> references;
        try { references = source.Module.GetMemberReferences().ToArray(); }
        catch (Exception error)
        {
            diagnostics.Add(new { stage = "member-reference-table", source = source.Locator(), error_type = error.GetType().Name, status = "unresolved" });
            return;
        }
        foreach (var reference in references)
        {
            if (reference is not (MethodReference or FieldReference)) continue;
            var owner = Element(reference.DeclaringType);
            Artifact? target = null;
            string availability, explanation;
            object? requested = null;
            if (owner.Scope is AssemblyNameReference assembly)
            {
                requested = Identity(assembly);
                var resolution = Resolve(assembly, universe);
                target = resolution.Target;
                availability = resolution.Status == "resolved" ? "pending" : "assembly-" + resolution.Status;
                explanation = resolution.Explanation;
            }
            else if (owner.Scope is ModuleDefinition module && module == source.Module)
            {
                target = source;
                availability = "pending";
                explanation = "Same supplied main module.";
            }
            else
            {
                availability = "unsupported-scope";
                explanation = "Secondary module or unrecognized metadata scope is not implicitly resolved.";
            }
            string? definitionToken = null, definitionSignature = null;
            bool? hasBody = null;
            if (target is not null)
            {
                var types = Types(target.Module.Types).Where(type => NamedTypeKey(type) == NamedTypeKey(owner)).ToArray();
                if (types.Length != 1)
                {
                    availability = types.Length > 1 ? "ambiguous-type" : target.Module.ExportedTypes.Any(type => ExportedTypeKey(type) == NamedTypeKey(owner)) ? "forwarded-or-exported-type" : "type-not-declared";
                    explanation = "Exact owner type is not uniquely declared in the selected main module; exported/forwarded or secondary-module types are not followed.";
                }
                else
                {
                    var type = types[0];
                    MemberReference[] matches = reference is MethodReference method
                        ? type.Methods.Where(candidate => MethodKey(candidate) == MethodKey(method.GetElementMethod())).Cast<MemberReference>().ToArray()
                        : type.Fields.Where(candidate => candidate.Name == reference.Name && TypeKey(candidate.FieldType) == TypeKey(((FieldReference)reference).FieldType)).Cast<MemberReference>().ToArray();
                    availability = matches.Length == 1 ? "declared" : matches.Length > 1 ? "ambiguous-member" : "member-not-declared";
                    explanation = matches.Length == 1 ? "Exact direct declaration has matching metadata signature. This does not establish runtime implementation, behavior, accessibility or successful loading." : "No unique direct declaration matches the full metadata signature. Inherited members, forwarders and loader substitutions remain unresolved.";
                    if (matches.Length == 1)
                    {
                        definitionToken = Token(matches[0].MetadataToken);
                        definitionSignature = matches[0].FullName;
                        if (matches[0] is MethodDefinition definition) hasBody = definition.HasBody;
                    }
                }
            }
            Count(counts, "member_" + availability);
            results.Add(new { source = source.Locator(), reference_token = Token(reference.MetadataToken), kind = reference is MethodReference ? "method" : "field", signature = reference.FullName, requested_assembly = requested, availability, selected_assembly = target?.Locator(), definition_token = definitionToken, definition_signature = definitionSignature, has_managed_body = hasBody, explanation });
        }
    }

    private static void InspectRuntime(Artifact source, List<object> results, List<object> diagnostics, Dictionary<string, int> counts)
    {
        foreach (var module in source.Module.ModuleReferences)
            results.Add(new { source = source.Locator(), kind = "module-reference", name = module.Name, token = Token(module.MetadataToken), status = "declared-not-resolved", boundary = "Native or secondary module name; filename search is not platform loader resolution." });
        foreach (var type in Types(source.Module.Types))
        foreach (var method in type.Methods)
        {
            if (method.IsPInvokeImpl && method.HasPInvokeInfo)
                results.Add(new { source = source.Locator(), kind = "pinvoke", member = method.FullName, token = Token(method.MetadataToken), module = method.PInvokeInfo.Module.Name, entry_point = method.PInvokeInfo.EntryPoint, status = "declared-not-resolved" });
            try
            {
                if (!method.HasBody) continue;
                foreach (var instruction in method.Body.Instructions)
                {
                    if (instruction.OpCode.Code is not (Code.Call or Code.Callvirt or Code.Newobj) || instruction.Operand is not MethodReference called) continue;
                    var name = called.DeclaringType.FullName;
                    var loaderNameCandidate = name == "System.Reflection.Assembly" && called.Name.StartsWith("Load", StringComparison.Ordinal)
                        || name == "System.Runtime.Loader.AssemblyLoadContext" && called.Name.StartsWith("Load", StringComparison.Ordinal)
                        || name == "System.Runtime.InteropServices.NativeLibrary" && called.Name is "Load" or "TryLoad" or "GetExport" or "TryGetExport"
                        || name == "System.AppDomain" && called.Name == "Load"
                        || name == "System.Type" && called.Name == "GetType";
                    if (loaderNameCandidate)
                    {
                        Count(counts, "runtime_loader_name_candidate");
                        results.Add(new { source = source.Locator(), kind = "loader-name-candidate", caller = method.FullName, token = Token(method.MetadataToken), il_offset = $"IL_{instruction.Offset:X4}", called = called.FullName, called_token = Token(called.MetadataToken), called_declaring_type = name, called_declaring_scope = ScopeIdentity(Element(called.DeclaringType).Scope), status = "syntactic-candidate", match_basis = "Declaring type name and method name only; signatures and declaring assembly identity do not authenticate a framework implementation.", framework_binding = "unproven", dynamic_loading_behavior = "unproven", boundary = "A matching name can belong to a local or external lookalike. Framework binding, reachability, argument values, guards and loading behavior are not established." });
                    }
                }
            }
            catch (Exception error)
            {
                diagnostics.Add(new { stage = "runtime-call-inventory", source = source.Locator(), member = method.FullName, token = Token(method.MetadataToken), error_type = error.GetType().Name, status = "unresolved" });
            }
        }
    }

    private static string MethodKey(MethodReference method) => JsonSerializer.Serialize(new { name = NameUnits(method.Name), generic_arity = method.GenericParameters.Count, has_this = method.HasThis, explicit_this = method.ExplicitThis, calling_convention = method.CallingConvention.ToString(), return_type = TypeKey(method.ReturnType), parameters = method.Parameters.Select(parameter => TypeKey(parameter.ParameterType)).ToArray() });

    // FullName is display text: namespace separators and nested-type separators
    // can also occur inside a metadata name. Keep the original components and
    // declaring chain separate. Encode code units before JSON key serialization
    // so replacement of lone surrogates cannot merge distinct metadata strings.
    private static string NameUnits(string value) => string.Concat(value.Select(unit => ((int)unit).ToString("X4")));
    private static string NamedTypeKey(TypeReference type) => JsonSerializer.Serialize(new { ns = NameUnits(type.Namespace), name = NameUnits(type.Name), declaring = type.DeclaringType is null ? null : NamedTypeKey(type.DeclaringType) });
    private static string ExportedTypeKey(ExportedType type) => JsonSerializer.Serialize(new { ns = NameUnits(type.Namespace), name = NameUnits(type.Name), declaring = type.DeclaringType is null ? null : ExportedTypeKey(type.DeclaringType) });

    private static string TypeKey(TypeReference type)
    {
        object identity = type switch
        {
            GenericParameter parameter => new { kind = "generic-parameter", owner = parameter.Type.ToString(), position = parameter.Position },
            GenericInstanceType instance => new { kind = "generic-instance", element = TypeKey(instance.ElementType), arguments = instance.GenericArguments.Select(TypeKey).ToArray() },
            ArrayType array => new { kind = "array", element = TypeKey(array.ElementType), vector = array.IsVector, dimensions = array.Dimensions.Select(dimension => new { lower = dimension.LowerBound, upper = dimension.UpperBound }).ToArray() },
            ByReferenceType reference => new { kind = "byref", element = TypeKey(reference.ElementType) },
            PointerType pointer => new { kind = "pointer", element = TypeKey(pointer.ElementType) },
            PinnedType pinned => new { kind = "pinned", element = TypeKey(pinned.ElementType) },
            SentinelType sentinel => new { kind = "sentinel", element = TypeKey(sentinel.ElementType) },
            OptionalModifierType optional => new { kind = "optional-modifier", element = TypeKey(optional.ElementType), modifier = TypeKey(optional.ModifierType) },
            RequiredModifierType required => new { kind = "required-modifier", element = TypeKey(required.ElementType), modifier = TypeKey(required.ModifierType) },
            FunctionPointerType function => new { kind = "function-pointer", convention = function.CallingConvention.ToString(), has_this = function.HasThis, explicit_this = function.ExplicitThis, returns = TypeKey(function.ReturnType), parameters = function.Parameters.Select(parameter => TypeKey(parameter.ParameterType)).ToArray() },
            _ => new { kind = "named", name = NamedTypeKey(type), value_type = type.IsValueType, scope = ScopeKey(type.Scope) }
        };
        return JsonSerializer.Serialize(identity);
    }

    private static string ScopeKey(IMetadataScope? scope) => scope switch
    {
        AssemblyNameReference assembly => IdentityKey(assembly),
        ModuleDefinition module when module.Assembly is not null => IdentityKey(module.Assembly.Name),
        ModuleDefinition module => "module:" + module.Name,
        ModuleReference module => "module-reference:" + module.Name,
        _ => "unsupported:" + scope?.Name
    };

    private static object ScopeIdentity(IMetadataScope? scope) => new
    {
        kind = scope switch { AssemblyNameReference => "assembly-reference", ModuleDefinition => "module-definition", ModuleReference => "module-reference", _ => "unsupported" },
        name = scope?.Name,
        token = scope is null ? null : Token(scope.MetadataToken),
        assembly_identity = scope switch { AssemblyNameReference assembly => Identity(assembly), ModuleDefinition module when module.Assembly is not null => Identity(module.Assembly.Name), _ => null },
        module_identity = scope is ModuleDefinition definition ? new { name = definition.Name, mvid = definition.Mvid.ToString("D") } : null,
        boundary = "Declared metadata scope only; assembly references do not identify the eventual loaded module or prove framework ownership."
    };

    private static TypeReference Element(TypeReference type) => type is TypeSpecification specification ? Element(specification.ElementType) : type;
    private static IEnumerable<TypeDefinition> Types(IEnumerable<TypeDefinition> types)
    {
        foreach (var type in types)
        {
            yield return type;
            foreach (var nested in Types(type.NestedTypes)) yield return nested;
        }
    }

    private static object Identity(AssemblyNameReference name) => new { name = name.Name, version = name.Version?.ToString(), culture = string.IsNullOrEmpty(name.Culture) ? "neutral" : name.Culture, public_key_token = Convert.ToHexString(name.PublicKeyToken ?? Array.Empty<byte>()).ToLowerInvariant(), retargetable = name.IsRetargetable, windows_runtime = name.IsWindowsRuntime, full_name = name.FullName };
    private static string IdentityKey(AssemblyNameReference name) => JsonSerializer.Serialize(Identity(name));
    private static string Token(MetadataToken token) => $"0x{token.ToUInt32():X8}";
    private static string Hash(byte[] bytes) => Convert.ToHexString(SHA256.HashData(bytes)).ToLowerInvariant();
    private static object OwnIdentity(string path) => new { path, sha256 = Hash(File.ReadAllBytes(path)) };
    private static void Count(Dictionary<string, int> counts, string key) => counts[key] = counts.GetValueOrDefault(key) + 1;

    private static object Config(Snapshot snapshot, List<object> diagnostics)
    {
        try
        {
            using var document = JsonDocument.Parse(snapshot.Bytes);
            if (document.RootElement.ValueKind != JsonValueKind.Object) throw new JsonException();
            CheckJsonKeys(document.RootElement);
            // Preserve the supplied configuration as data without evaluating asset
            // paths, package restore commands or runtime probing policy.
            return new { path = snapshot.Path, sha256 = snapshot.Hash, status = "parsed-declaration", data = document.RootElement.Clone(), boundary = "Supplied configuration only; listed assets and runtime policy are not resolved or executed." };
        }
        catch (JsonException error)
        {
            diagnostics.Add(new { stage = "configuration", path = snapshot.Path, sha256 = snapshot.Hash, error_type = error.GetType().Name, status = "unparsed" });
            return new { path = snapshot.Path, sha256 = snapshot.Hash, status = "unparsed" };
        }
    }

    private static void CheckJsonKeys(JsonElement element)
    {
        if (element.ValueKind == JsonValueKind.Object)
        {
            var keys = new HashSet<string>(StringComparer.Ordinal);
            foreach (var property in element.EnumerateObject())
            {
                if (!keys.Add(property.Name)) throw new JsonException("Duplicate configuration key.");
                CheckJsonKeys(property.Value);
            }
        }
        else if (element.ValueKind == JsonValueKind.Array)
            foreach (var item in element.EnumerateArray()) CheckJsonKeys(item);
    }

    private static IEnumerable<string> Enumerate(IEnumerable<string> roots)
    {
        foreach (var root in roots)
        {
            var pending = new Stack<string>();
            pending.Push(root);
            while (pending.TryPop(out var directory))
            {
                Checked(directory, true);
                foreach (var entry in Directory.EnumerateFileSystemEntries(directory).OrderBy(path => path, Paths))
                {
                    Checked(entry, true);
                    if (Directory.Exists(entry)) pending.Push(entry);
                    else if (File.Exists(entry) && (entry.EndsWith(".dll", StringComparison.OrdinalIgnoreCase) || entry.EndsWith(".exe", StringComparison.OrdinalIgnoreCase) || entry.EndsWith(".deps.json", StringComparison.OrdinalIgnoreCase) || entry.EndsWith(".runtimeconfig.json", StringComparison.OrdinalIgnoreCase))) yield return entry;
                }
            }
        }
    }

    private static string Checked(string path, bool exists)
    {
        var full = Path.GetFullPath(path);
        var current = full;
        while (current is not null)
        {
            if (File.Exists(current) || Directory.Exists(current))
                if ((File.GetAttributes(current) & FileAttributes.ReparsePoint) != 0) throw new IOException("Reparse path refused.");
            current = Path.GetDirectoryName(current);
        }
        if (exists && !File.Exists(full) && !Directory.Exists(full)) throw new IOException("Selected path does not exist.");
        return full;
    }

    private static bool Within(string path, string root)
    {
        var relative = Path.GetRelativePath(root, path);
        return !Path.IsPathRooted(relative) && relative != ".." && !relative.StartsWith(".." + Path.DirectorySeparatorChar, StringComparison.Ordinal);
    }

    private static void Publish(string output, byte[] bytes)
    {
        var directory = Path.GetDirectoryName(output)!;
        Directory.CreateDirectory(directory);
        Checked(directory, true);
        var temporary = Path.Combine(directory, ".xa-dependencies-" + Guid.NewGuid().ToString("N") + ".tmp");
        try
        {
            using (var stream = new FileStream(temporary, FileMode.CreateNew, FileAccess.Write, FileShare.None))
            {
                stream.Write(bytes);
                stream.WriteByte((byte)'\n');
                stream.Flush(true);
            }
            Checked(output, false);
            File.Move(temporary, output, false);
        }
        finally
        {
            if (File.Exists(temporary)) File.Delete(temporary);
        }
    }

    private sealed record Options(string? Input, string? Output, List<string> Roots, bool Help);
    private sealed record Resolution(string Status, Artifact[] Candidates, Artifact? Target, string Explanation);
    private sealed record Snapshot(string Path, byte[] Bytes, string Hash)
    {
        internal static Snapshot Read(string path)
        {
            Checked(path, true);
            var bytes = File.ReadAllBytes(path);
            return new(path, bytes, ManagedDependencies.Hash(bytes));
        }
    }

    private sealed class NoAmbientResolver : IAssemblyResolver
    {
        public AssemblyDefinition Resolve(AssemblyNameReference name) => throw new AssemblyResolutionException(name);
        public AssemblyDefinition Resolve(AssemblyNameReference name, ReaderParameters parameters) => throw new AssemblyResolutionException(name);
        public void Dispose() { }
    }

    private sealed class Artifact : IDisposable
    {
        internal readonly Snapshot Snapshot;
        internal readonly AssemblyDefinition Assembly;
        internal ModuleDefinition Module => Assembly.MainModule;
        private readonly MemoryStream stream;
        internal Artifact(Snapshot snapshot)
        {
            Snapshot = snapshot;
            stream = new MemoryStream(snapshot.Bytes, false);
            try { Assembly = AssemblyDefinition.ReadAssembly(stream, new ReaderParameters { ReadSymbols = false, ReadingMode = ReadingMode.Deferred, AssemblyResolver = new NoAmbientResolver() }); }
            catch { stream.Dispose(); throw; }
        }
        internal object Locator() => new { path = Snapshot.Path, sha256 = Snapshot.Hash, bytes = Snapshot.Bytes.LongLength, identity = Identity(Assembly.Name), mvid = Module.Mvid.ToString("D") };
        public void Dispose() { Assembly.Dispose(); stream.Dispose(); }
    }
}
