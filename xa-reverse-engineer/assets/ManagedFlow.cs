#if MANAGED_FLOW
using System.Globalization;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using dnlib.DotNet;
using dnlib.DotNet.Emit;
using Echo.ControlFlow.Construction;
using Echo.DataFlow;
using Echo.DataFlow.Construction;
using Echo.Platforms.Dnlib;
using IVariable = Echo.Code.IVariable;
using Echo.DataFlow.Emulation;

// Echo supplies CFG and producer dependencies. This adapter only interprets a
// bounded constant domain and emits private, artifact-bound static evidence.
static class ManagedFlow
{
    const string Version = "1.0.2";
    const int MaxInstructions = 20000, MaxDepth = 128, MaxVisits = 100000, MaxText = 65536, MaxGraphs = 64, MaxEdges = 200000, MaxTrace = 8192;
    const int MaxUtf16EvidenceUnits = 4096, MaxMetadataNameEvidenceBytes = 4096;

    public static int Run(string[] args)
    {
        string? input = null, output = null;
        var selected = new HashSet<uint>();
        try
        {
            for (var i = 0; i < args.Length; i++)
            {
                if (args[i] == "--help")
                {
                    Console.WriteLine("flow --input DLL --out JSON [--method-token 0x06000001 (repeat)]");
                    Console.WriteLine("Static producer-graph evidence only. No target loading, invocation or execution.");
                    return 0;
                }
                if (i + 1 >= args.Length) throw new ArgumentException("Missing option value.");
                switch (args[i++])
                {
                    case "--input": input = args[i]; break;
                    case "--out": output = args[i]; break;
                    case "--method-token": selected.Add(args[i].StartsWith("0x", StringComparison.OrdinalIgnoreCase)
                        ? uint.Parse(args[i][2..], NumberStyles.HexNumber, CultureInfo.InvariantCulture)
                        : uint.Parse(args[i], CultureInfo.InvariantCulture)); break;
                    default: throw new ArgumentException("Unknown flow option.");
                }
            }
            if (input is null || output is null) throw new ArgumentException("Explicit --input and --out are required.");
            input = Path.GetFullPath(input); output = Path.GetFullPath(output);
            RejectLinks(input); RejectLinks(output);
            if (!File.Exists(input)) throw new IOException("Input is not a file.");
            var relative = Path.GetRelativePath(Path.GetDirectoryName(input)!, output);
            if (!Path.IsPathRooted(relative) && relative != ".." && !relative.StartsWith(".." + Path.DirectorySeparatorChar, StringComparison.Ordinal))
                throw new IOException("Flow output must be outside the input directory tree.");
            if (File.Exists(output) || Directory.Exists(output)) throw new IOException("Output already exists.");
            var snapshot = File.ReadAllBytes(input);
            var hash = Hash(snapshot);
            var methods = new List<object>();
            var issues = new List<object>();
            using var module = ModuleDefMD.Load(snapshot, new ModuleCreationOptions { TryToLoadPdbFromDisk = false });
            var all = module.GetTypes().SelectMany(t => t.Methods).ToArray();
            var matches = all.Where(m => selected.Count == 0 || selected.Contains(m.MDToken.Raw)).ToArray();
            foreach (var missing in selected.Except(matches.Select(m => m.MDToken.Raw)))
                issues.Add(new { kind = "missing_method_token", token = $"0x{missing:X8}" });
            foreach (var method in matches)
                methods.Add(Analyze(method));
            var fresh = Hash(File.ReadAllBytes(input)) == hash;
            if (!fresh) issues.Add(new { kind = "input_changed_after_snapshot" });
            var statuses = methods.Select(m => JsonSerializer.SerializeToElement(m).GetProperty("status").GetString()!).GroupBy(s => s).ToDictionary(g => g.Key, g => g.Count());
            var partial = issues.Count != 0 || statuses.Keys.Any(s => s is "partial" or "unsupported" or "analysis_failed");
            var report = new
            {
                schema = "xa-managed-flow-v1", analyzer_version = Version, target_execution = false,
                analysis_status = partial ? "partial" : "complete_for_declared_supported_scope", method_status_counts = statuses,
                artifact = new { path = input, sha256 = hash, bytes = snapshot.LongLength, mvid = module.Mvid?.ToString() },
                source_unchanged_after_scan = fresh,
                analyzer_binary = FileIdentity(typeof(ManagedFlow).Assembly.Location),
                runtime = new { version = Environment.Version.ToString(), host = Environment.ProcessPath is string host ? FileIdentity(host) : null, architecture = System.Runtime.InteropServices.RuntimeInformation.ProcessArchitecture.ToString() },
                engine = new { package = "Echo.Platforms.Dnlib", version = "1.0.0-master.378", commit = "29b55db972929240c21fe2cd2c20f120f0cf901f", dnlib_version = "4.5.0", files = EngineFiles() },
                limits = new { max_method_instructions = MaxInstructions, max_producer_depth = MaxDepth, max_producer_visits_per_root_analysis = MaxVisits, max_graphs_per_root_analysis = MaxGraphs, max_edges_per_graph = MaxEdges, max_trace_entries = MaxTrace, max_string_characters = MaxText, max_utf16_evidence_code_units = MaxUtf16EvidenceUnits, max_method_name_evidence_bytes = MaxMetadataNameEvidenceBytes, helper_expansion_depth = 8 },
                coverage = new { total_methods = all.Length, selected_methods = matches.Length, excluded_methods = all.Length - matches.Length, selection_tokens = selected.Order().Select(t => $"0x{t:X8}").ToArray(), scope = "String and integer arguments, string field stores and string/integer returns; producer graphs retained. Unknown or differing producers are unresolved. This is not whole-program semantic completeness." },
                text_representation = new
                {
                    binding_values = "String value and stack_value are exported only when well-formed UTF-16; unpaired surrogates remain unresolved with exact hexadecimal UTF-16 code units.",
                    diagnostic_text = "Method/consumer/type names, producer traces, transformations, graph instruction text and messages are display-only; JSON may replace unpaired surrogates in these fields. Use the artifact SHA-256, module MVID, metadata tokens, IL offsets and explicit code-unit evidence for exact identity/value claims.",
                    metadata_tokens = "Method and consumer tokens identify declarations or references in the input module, not an authenticated external runtime implementation.",
                    code_units = "Space-separated uppercase four-hex-digit UTF-16 code units in original order, without Unicode normalization or replacement. Evidence extents declare complete or prefix, total/retained counts and SHA-256 over all original little-endian code-unit bytes.",
                    evidence_limits = "Code-unit and raw method-name hex projections are bounded separately. Incomplete prefixes are partial evidence; hashes cover full original content. These bounds do not cap older display text or total report size."
                },
                methods, issues,
                boundary = "Constants describe all graph producers reaching the selected use, not unconditional execution. Sink names are classification leads. Field stores identify the offered assignment value only. Framework models assume the named standard implementation; referenced runtime bodies are not analyzed. Static helper expansion never invokes target code. Exception regions and unsupported memory flow remain partial."
            };
            WriteNewJson(output, report);
            Console.WriteLine($"flow_report={output}");
            Console.WriteLine($"selected_methods={matches.Length}");
            Console.WriteLine($"flow_status={(partial ? "partial" : "complete_for_declared_supported_scope")}");
            Console.WriteLine("target_execution=false");
            return partial ? 1 : 0;
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or ArgumentException or FormatException or OverflowException or BadImageFormatException)
        {
            Console.Error.WriteLine($"Flow request refused ({ex.GetType().Name}): {ex.Message}");
            return 2;
        }
    }

    static object Analyze(MethodDef method)
    {
        var identity = Identity(method);
        var nameBytes = method.Name.Data;
        var retainedNameBytes = Math.Min(nameBytes.Length, MaxMetadataNameEvidenceBytes);
        var locator = new { token = $"0x{method.MDToken.Raw:X8}", mvid = method.Module.Mvid?.ToString(), declaring_type_token = $"0x{method.DeclaringType.MDToken.Raw:X8}", method_name_utf8_hex = Convert.ToHexString(nameBytes.AsSpan(0, retainedNameBytes)), method_name_utf8_evidence = new { total_bytes = nameBytes.Length, retained_bytes = retainedNameBytes, complete = retainedNameBytes == nameBytes.Length, sha256 = Hash(nameBytes) } };
        var metadataIssues = new List<object>();
        if (retainedNameBytes != nameBytes.Length) metadataIssues.Add(new { kind = "metadata_evidence", reason_code = "metadata_name_evidence_limit", reason = "Raw method-name evidence is a bounded prefix, not the complete name; use the full-content hash and input token/MVID.", method_token = locator.token });
        if (!method.HasBody) return new { method = identity, method_locator = locator, status = metadataIssues.Count == 0 ? "no_il_body" : "partial", body_status = "no_il_body", evidence_issues = metadataIssues, bindings = Array.Empty<object>() };
        var issue = MethodIssue(method);
        if (issue is not null) return new { method = identity, method_locator = locator, status = "unsupported", issue, evidence_issues = metadataIssues, instruction_count = method.Body.Instructions.Count, bindings = Array.Empty<object>() };
        try
        {
            var context = new Context(method, Array.Empty<Value>(), new HashSet<uint>());
            context.ValidateBoundaries();
            var bindings = new List<object>();
            var unresolved = new List<object>(metadataIssues);
            foreach (var node in context.Nodes.OrderBy(n => n.Offset))
            {
                var instruction = node.Instruction;
                if (instruction is null) continue;
                if (instruction.OpCode.Code is Code.Call or Code.Callvirt or Code.Newobj && instruction.Operand is IMethod called && called.MethodSig is not null)
                {
                    var signature = called.MethodSig;
                    var receiver = signature.HasThis && instruction.OpCode.Code != Code.Newobj ? 1 : 0;
                    if (node.StackDependencies.Count != signature.Params.Count + receiver)
                    {
                        unresolved.Add(new { use = "call", il_offset = Offset(instruction), reason = "call argument shape differs from signature" });
                        continue;
                    }
                    for (var index = 0; index < signature.Params.Count; index++)
                    {
                        if (!Relevant(signature.Params[index])) continue;
                        Record(Coerce(context.ResolveDependency(node.StackDependencies[index + receiver]), signature.Params[index], "call parameter"), "call_argument", called.FullName, instruction, index, signature.Params[index]);
                    }
                }
                else if (instruction.OpCode.Code is Code.Stfld or Code.Stsfld && instruction.Operand is IField field && field.FieldSig?.Type.ElementType == ElementType.String)
                {
                    if (node.StackDependencies.Count == 0) continue;
                    Record(Coerce(context.ResolveDependency(node.StackDependencies[^1]), field.FieldSig.Type, "field storage"), "field_store", field.FullName, instruction, null, field.FieldSig.Type);
                }
                else if (instruction.OpCode.Code == Code.Ret && Relevant(method.ReturnType) && node.StackDependencies.Count == 1)
                    Record(Coerce(context.ResolveDependency(node.StackDependencies[0]), method.ReturnType, "return slot"), "return_value", method.FullName, instruction, null, method.ReturnType);
            }
            var graph = context.Nodes.OrderBy(n => n.Offset).Select(n =>
            {
                var evidence = n.Instruction?.OpCode.Code == Code.Ldstr && n.Instruction.Operand is string literal && HasUnpairedSurrogate(literal) ? ProjectUtf16(literal) : null;
                if (evidence is not null && !evidence.Complete)
                    unresolved.Add(new { kind = "literal_evidence", reason_code = "utf16_evidence_limit", reason = "Literal UTF-16 evidence is a bounded prefix, not the complete operand; use the full-content hash and input token/IL offset.", method_token = locator.token, il_offset = Offset(n.Instruction!) });
                return new
                {
                    il_offset = n.Instruction is null ? null : Offset(n.Instruction), instruction = n.Instruction?.ToString(), external = n.IsExternal,
                    string_operand_utf16_code_units = evidence?.CodeUnits, string_operand_utf16_evidence = EvidenceExtent(evidence),
                    stack_producers = n.StackDependencies.Select(d => d.Select(s => SourceNode(s.Node)).Order().ToArray()).ToArray(),
                    local_producers = n.VariableDependencies.Select(d => new { variable = d.Variable.Name, producers = d.Select(s => SourceNode(s.Node)).Order().ToArray() }).ToArray()
                };
            }).ToArray();
            return new
            {
                method = identity, method_locator = locator, status = unresolved.Count == 0 ? "analyzed" : "partial", instruction_count = method.Body.Instructions.Count,
                reachable_graph_nodes = context.Nodes.Length, bindings, unresolved, producer_graph = graph
            };
            void Record(Value value, string kind, string consumer, Instruction instruction, int? argument, TypeSig declaredType)
            {
                var consumerToken = kind == "return_value" ? method.MDToken.Raw : instruction.Operand is IMethod called ? called.MDToken.Raw : instruction.Operand is IField field ? field.MDToken.Raw : 0;
                var consumerLocator = $"0x{consumerToken:X8}";
                if (value.Error is not null)
                    unresolved.Add(new { kind, consumer, consumer_metadata_token = consumerLocator, il_offset = Offset(instruction), argument_index = argument, reason = value.Error, producer_trace = value.Trace });
                else
                {
                    object? effective = value.Data;
                    var effectiveKind = value.Kind;
                    switch (declaredType.RemovePinnedAndModifiers().ElementType)
                    {
                        case ElementType.U4: effective = unchecked((uint)(int)value.Data!); effectiveKind = "u4"; break;
                        case ElementType.U8: effective = unchecked((ulong)(long)value.Data!); effectiveKind = "u8"; break;
                        case ElementType.U1: effectiveKind = "u1"; break;
                        case ElementType.I1: effectiveKind = "i1"; break;
                        case ElementType.U2: effectiveKind = "u2"; break;
                        case ElementType.I2: effectiveKind = "i2"; break;
                        case ElementType.Char: effectiveKind = "char"; break;
                        case ElementType.Boolean: effective = (int)value.Data! != 0; effectiveKind = "boolean"; break;
                    }
                    // Guard the final exported slots, including values created by
                    // helpers and transformations of initially valid strings.
                    if (effective is string text && HasUnpairedSurrogate(text) || value.Data is string stackText && HasUnpairedSurrogate(stackText))
                    {
                        var valueEvidence = effective is string exact ? ProjectUtf16(exact) : null;
                        var stackEvidence = ReferenceEquals(effective, value.Data) ? valueEvidence : value.Data is string stackExact ? ProjectUtf16(stackExact) : null;
                        unresolved.Add(new { kind, consumer, consumer_metadata_token = consumerLocator, il_offset = Offset(instruction), argument_index = argument, reason_code = "non_scalar_utf16", reason = "String contains unpaired UTF-16 surrogates; value and stack_value are withheld because JSON text would replace code units.", value_utf16_code_units = valueEvidence?.CodeUnits, value_utf16_evidence = EvidenceExtent(valueEvidence), stack_value_utf16_code_units = stackEvidence?.CodeUnits, stack_value_utf16_evidence = EvidenceExtent(stackEvidence), evidence_limit_reason = valueEvidence?.Complete == false || stackEvidence?.Complete == false ? "UTF-16 evidence prefix limit reached; retained code units are incomplete and full-content hashes identify the original value." : null, producer_trace = value.Trace, transformations = value.Steps });
                        return;
                    }
                    bindings.Add(new { kind, consumer, consumer_metadata_token = consumerLocator, il_offset = Offset(instruction), argument_index = argument, declared_type = declaredType.FullName, value_kind = effectiveKind, value = effective, stack_kind = value.Kind, stack_value = value.Data, producer_trace = value.Trace, transformations = value.Steps, binding = "all_graph_producers_agree", sink_semantics = "consumer identity only; names do not prove behavior" });
                }
            }
        }
        catch (Exception ex)
        {
            return new { method = identity, method_locator = locator, status = "analysis_failed", issue = ex.GetType().Name + ": " + ex.Message, evidence_issues = metadataIssues, instruction_count = method.Body.Instructions.Count, bindings = Array.Empty<object>() };
        }
    }

    sealed class Context
    {
        public readonly MethodDef Method;
        public readonly DataFlowNode<Instruction>[] Nodes;
        readonly Value[] arguments;
        readonly HashSet<uint> helperChain;
        readonly HashSet<int> addressTaken;
        readonly HashSet<int> argumentAddressTaken;
        readonly Dictionary<DataFlowNode<Instruction>, Value> cache = new();
        readonly HashSet<DataFlowNode<Instruction>> visiting = new();
        readonly AnalysisBudget budget;

        public Context(MethodDef method, Value[] arguments, HashSet<uint> helperChain, AnalysisBudget? sharedBudget = null)
        {
            budget = sharedBudget ?? new AnalysisBudget();
            if (++budget.Graphs > MaxGraphs) throw new InvalidOperationException("static helper graph limit reached");
            Method = method; this.arguments = arguments; this.helperChain = new(helperChain) { method.MDToken.Raw };
            addressTaken = method.Body.Instructions.Where(i => i.OpCode.Code is Code.Ldloca or Code.Ldloca_S)
                .Select(i => i.GetLocal(method.Body.Variables)?.Index ?? -1).ToHashSet();
            argumentAddressTaken = method.Body.Instructions.Where(i => i.OpCode.Code is Code.Ldarga or Code.Ldarga_S)
                .Select(i => i.GetParameter(method.Parameters)?.Index ?? -1).ToHashSet();
            var architecture = new CilArchitecture(method);
            var variables = new List<IVariable>();
            foreach (var instruction in method.Body.Instructions)
            {
                architecture.GetReadVariables(in instruction, variables);
                architecture.GetWrittenVariables(in instruction, variables);
            }
            var seeds = variables.Distinct().ToDictionary(v => v, v => v is CilParameter p && p.Parameter.Index < arguments.Length
                ? arguments[p.Parameter.Index] : Unknown("incoming or initial variable " + v.Name));
            var transitioner = new SeededTransitioner(architecture, seeds, method);
            var builder = new SymbolicFlowGraphBuilder<Instruction>(architecture, method.Body.Instructions, transitioner);
            _ = builder.ConstructFlowGraph(0);
            Nodes = transitioner.DataFlowGraph.Nodes.ToArray();
            if (Nodes.Sum(n => (long)n.StackDependencies.EdgeCount + n.VariableDependencies.EdgeCount) > MaxEdges)
                throw new InvalidOperationException("producer graph edge limit reached");
        }

        public void ValidateBoundaries()
        {
            foreach (var node in Nodes)
            {
                if (node.Instruction is not Instruction instruction) continue;
                if (instruction.IsStloc() || instruction.OpCode.Code is Code.Starg or Code.Starg_S) _ = Resolve(node, 0);
                else if (instruction.OpCode.Code is Code.Call or Code.Callvirt or Code.Newobj && instruction.Operand is IMethod method && method.MethodSig is not null)
                {
                    var receiver = method.MethodSig.HasThis && instruction.OpCode.Code != Code.Newobj ? 1 : 0;
                    if (node.StackDependencies.Count != method.MethodSig.Params.Count + receiver) throw new InvalidProgramException("Call stack arity differs from its signature.");
                    for (var index = 0; index < method.MethodSig.Params.Count; index++)
                        _ = Coerce(ResolveDependency(node.StackDependencies[index + receiver]), method.MethodSig.Params[index], "call parameter");
                    if (receiver != 0) _ = Coerce(ResolveDependency(node.StackDependencies[0]), method.DeclaringType.ToTypeSig(), "call receiver");
                }
                else if (instruction.OpCode.Code is Code.Stfld or Code.Stsfld && instruction.Operand is IField field && field.FieldSig is not null && node.StackDependencies.Count > 0)
                    _ = Coerce(ResolveDependency(node.StackDependencies[^1]), field.FieldSig.Type, "field storage");
                else if (instruction.OpCode.Code == Code.Ret && node.StackDependencies.Count == 1)
                    _ = Coerce(ResolveDependency(node.StackDependencies[0]), Method.ReturnType, "return slot");
            }
        }

        public Value ResolveDependency(IEnumerable<DataSource<Instruction>> sources, int depth = 0)
        {
            var values = sources.Select(s => Resolve(s.Node, depth + 1)).ToArray();
            if (values.Length == 0) return Unknown("no producer, including incoming parameter or uninitialized local");
            return Join(values);
        }

        Value Resolve(DataFlowNode<Instruction> node, int depth)
        {
            if (depth > MaxDepth || ++budget.Visits > MaxVisits) return Unknown("producer analysis limit reached");
            if (cache.TryGetValue(node, out var cached)) return cached;
            if (node is ExternalDataSourceNode<Instruction> external && external.Source is InitialValue initial) return initial.Value;
            if (node.IsExternal || node.Instruction is null) return Unknown("external producer");
            if (!visiting.Add(node)) return Unknown("cyclic producer dependency");
            Value value;
            var instruction = node.Instruction;
            var trace = $"0x{Method.MDToken.Raw:X8}:{instruction}";
            try
            {
                Value Stack(int index) => index >= 0 && index < node.StackDependencies.Count
                    ? ResolveDependency(node.StackDependencies[index], depth + 1) : Unknown("missing stack dependency");
                var code = instruction.OpCode.Code;
                if (code == Code.Ldstr) value = Known("string", (string)instruction.Operand);
                else if (code == Code.Ldnull) value = Known("null", null);
                else if (instruction.IsLdcI4()) value = Known("i4", instruction.GetLdcI4Value());
                else if (code == Code.Ldc_I8) value = Known("i8", (long)instruction.Operand);
                else if (instruction.IsLdloc())
                {
                    var local = instruction.GetLocal(Method.Body.Variables);
                    value = local is null || addressTaken.Contains(local.Index) ? Unknown("local address escapes; mutation is not modeled")
                        : Join(node.VariableDependencies.Select(d => ResolveDependency(d, depth + 1)).ToArray());
                }
                else if (instruction.IsStloc()) value = Coerce(Stack(0), instruction.GetLocal(Method.Body.Variables)!.Type, "local storage");
                else if (code is Code.Starg or Code.Starg_S) value = Coerce(Stack(0), instruction.GetParameter(Method.Parameters)!.Type, "parameter storage");
                else if (code == Code.Dup) value = Stack(0);
                else if (instruction.IsLdarg())
                {
                    var parameter = instruction.GetParameter(Method.Parameters);
                    value = parameter is null || argumentAddressTaken.Contains(parameter.Index) ? Unknown("argument address escapes; mutation is not modeled")
                        : Join(node.VariableDependencies.Select(d => ResolveDependency(d, depth + 1)).ToArray());
                }
                else if (code is Code.Add or Code.Sub or Code.Mul or Code.Xor or Code.And or Code.Or or Code.Shl or Code.Shr or Code.Shr_Un)
                    value = Arithmetic(code, Stack(0), Stack(1));
                else if (code is Code.Neg or Code.Not or Code.Conv_U1 or Code.Conv_U2 or Code.Conv_I1 or Code.Conv_I2)
                    value = Unary(code, Stack(0));
                else if (code is Code.Call or Code.Callvirt && instruction.Operand is IMethod called)
                    value = Call(node, called, depth + 1);
                else value = Unknown("unsupported producer opcode " + code);
            }
            catch (Exception ex) when (ex is FormatException or ArgumentException or OverflowException or InvalidCastException)
            {
                value = Unknown("static model rejected input: " + ex.GetType().Name);
            }
            finally { visiting.Remove(node); }
            value = value with { Trace = value.Trace.Append(trace).Distinct().Order().ToArray() };
            if (value.Trace.Length > MaxTrace) value = Unknown("producer trace limit reached; trace truncated", value.Trace.Take(MaxTrace));
            if (value.Kind == "string" && value.Data is string text && text.Length > MaxText)
                value = Unknown("string length limit reached", value.Trace);
            cache[node] = value;
            return value;
        }

        Value Call(DataFlowNode<Instruction> node, IMethod method, int depth)
        {
            var values = node.StackDependencies.Select(d => ResolveDependency(d, depth + 1)).ToArray();
            if (method.MethodSig is null) return Unknown("missing call signature");
            var receiver = method.MethodSig.HasThis ? 1 : 0;
            if (values.Length != method.MethodSig.Params.Count + receiver) throw new InvalidProgramException("Call stack arity differs from signature.");
            for (var i = 0; i < method.MethodSig.Params.Count; i++) values[i + receiver] = Coerce(values[i + receiver], method.MethodSig.Params[i], "call parameter");
            if (receiver != 0) values[0] = Coerce(values[0], method.DeclaringType.ToTypeSig(), "call receiver");
            if (values.Any(v => v.Error is not null)) return Unknown("unknown call input: " + string.Join("; ", values.Where(v => v.Error is not null).Select(v => v.Error).Distinct()), values.SelectMany(v => v.Trace));
            Value Modeled(string kind, object? data, string model) => new(kind, data, values.SelectMany(v => v.Trace).Distinct().Order().ToArray(), values.SelectMany(v => v.Steps).Append(model + " at " + NodeLocator(node)).Distinct().Order().ToArray(), null);
            var name = method.FullName;
            if (FrameworkMethod(method))
            {
                if (StringConcat(method) && values.All(v => v.Kind is "string" or "null"))
                    return values.Sum(v => (long)((v.Data as string)?.Length ?? 0)) > MaxText ? Unknown("string length limit reached before concatenation") : Modeled("string", string.Concat(values.Select(v => v.Data as string)), "framework String.Concat");
                if (ModelSignature(method, "System", "String", "Replace", true, "string", "char", "char") && values.Length == 3 && values[0].Data is string original && values[1].Data is int from && values[2].Data is int to)
                    return Modeled("string", original.Replace((char)from, (char)to), "framework String.Replace(char,char)");
                if (ModelSignature(method, "System", "String", "Replace", true, "string", "string", "string") && values.Length == 3 && values[0].Data is string source && values[1].Data is string oldValue && values[2].Kind is "string" or "null")
                {
                    var replacement = values[2].Data as string ?? "";
                    if (oldValue.Length == 0) return Unknown("String.Replace old value is empty");
                    long length = source.Length;
                    for (var position = 0; (position = source.IndexOf(oldValue, position, StringComparison.Ordinal)) >= 0; position += oldValue.Length)
                    {
                        length += replacement.Length - oldValue.Length;
                        if (length > MaxText) return Unknown("string length limit reached before replacement allocation");
                    }
                    return Modeled("string", source.Replace(oldValue, replacement, StringComparison.Ordinal), "framework String.Replace(string,string)");
                }
                if (ByteConversion(method) && values.Length == 1 && values[0].Data is string encoded && encoded.Length <= MaxText)
                    return Modeled("bytes", method.Name == "FromBase64String" ? Convert.FromBase64String(encoded) : Convert.FromHexString(encoded), name);
                if (EncodingFactory(method))
                    return Modeled("encoding", method.Name == "get_UTF8" ? "utf8" : method.Name == "get_ASCII" ? "ascii" : "utf16le", name);
                if (ModelSignature(method, "System.Text", "Encoding", "GetString", true, "string", "bytes") && values.Length == 2 && values[0].Kind == "encoding" && values[1].Data is byte[] bytes)
                {
                    // Mutable byte arrays are folded only when the producer is the
                    // immediately preceding conversion; no aliases or intervening call.
                    var producer = node.StackDependencies[1].ToArray();
                    var index = Method.Body.Instructions.IndexOf(node.Instruction);
                    if (producer.Length != 1 || index == 0 || !ReferenceEquals(producer[0].Node.Instruction, Method.Body.Instructions[index - 1]) ||
                        producer[0].Node.Instruction?.OpCode.Code != Code.Call || producer[0].Node.Instruction?.Operand is not IMethod byteProducer ||
                        !ByteConversion(byteProducer))
                        return Unknown("byte-array alias/mutation safety not established", values.SelectMany(v => v.Trace));
                    var encoding = values[0].Data as string;
                    // Replacement fallback differs between framework generations.
                    // Only valid Unicode is folded; malformed input stays unknown.
                    Encoding decoder = encoding == "utf8" ? new UTF8Encoding(false, true) : encoding == "ascii" ? Encoding.ASCII : new UnicodeEncoding(false, false, true);
                    return Modeled("string", decoder.GetString(bytes), "framework Encoding.GetString; immediate conversion output; Unicode validity checked strictly");
                }
            }
            // Resolve only MethodDef operands from this same parsed module. Do not
            // call dnlib resolvers, load referenced modules or invoke target code.
            if (method is MethodDef target && ReferenceEquals(target.Module, Method.Module) && target.IsStatic && !target.HasGenericParameters && values.All(v => v.Kind is "string" or "null" or "i4" or "i8") && Relevant(target.ReturnType))
            {
                if (helperChain.Count >= 8 || helperChain.Contains(target.MDToken.Raw)) return Unknown("recursive or over-depth static helper");
                var issue = MethodIssue(target);
                if (issue is not null) return Unknown("static helper is unsupported: " + issue);
                var helper = new Context(target, values, helperChain, budget);
                helper.ValidateBoundaries();
                var returns = helper.Nodes.Where(n => n.Instruction?.OpCode.Code == Code.Ret && n.StackDependencies.Count == 1)
                    .Select(n => Coerce(helper.ResolveDependency(n.StackDependencies[0]), target.ReturnType, "return slot")).ToArray();
                var result = Join(returns);
                return result with { Steps = result.Steps.Append("static producer expansion of " + Identity(target) + "; target not executed").ToArray() };
            }
            return Unknown("call result has no selected pure static model: " + name, values.SelectMany(v => v.Trace));
        }
        string NodeLocator(DataFlowNode<Instruction> node) => $"0x{Method.MDToken.Raw:X8}:IL_{node.Offset:X4}";
    }
    sealed class AnalysisBudget { public int Graphs; public int Visits; }

    sealed record InitialValue(string Name, Value Value);
    sealed class SeededTransitioner : CilStateTransitioner
    {
        readonly Dictionary<IVariable, ExternalDataSourceNode<Instruction>> seeds;
        readonly MethodDef method;
        public SeededTransitioner(CilArchitecture architecture, Dictionary<IVariable, Value> values, MethodDef method) : base(architecture)
        {
            this.method = method;
            seeds = values.ToDictionary(p => p.Key, p => new ExternalDataSourceNode<Instruction>(new InitialValue(p.Key.Name, p.Value)));
            foreach (var node in seeds.Values) DataFlowGraph.Nodes.Add(node);
        }
        public override SymbolicProgramState<Instruction> GetInitialState(long entrypointAddress)
        {
            var state = base.GetInitialState(entrypointAddress);
            var variables = state.Variables;
            foreach (var pair in seeds)
                variables = variables.SetItem(pair.Key, SymbolicValue<Instruction>.CreateVariableValue(pair.Value, pair.Key));
            return state.WithVariables(variables);
        }
        public override void GetTransitions(in SymbolicProgramState<Instruction> currentState, in Instruction instruction, IList<StateTransition<Instruction>> transitionsBuffer)
        {
            if (instruction.OpCode.Code is Code.Ret or Code.Throw)
            {
                var expected = instruction.OpCode.Code == Code.Throw || method.ReturnType.ElementType != ElementType.Void ? 1 : 0;
                if (currentState.Stack.Count() != expected) throw new InvalidProgramException("Terminal evaluation stack does not match the instruction/return signature.");
            }
            base.GetTransitions(in currentState, in instruction, transitionsBuffer);
        }
    }

    static Value Coerce(Value value, TypeSig type, string boundary)
    {
        if (value.Error is not null) return value;
        type = type.RemovePinnedAndModifiers();
        var element = type.ElementType;
        Value Converted(int result) => value with { Kind = "i4", Data = result, Steps = value.Steps.Append($"CLI {boundary} {type.FullName}: truncate then extend on load").ToArray() };
        if (element is ElementType.I1 or ElementType.U1 or ElementType.I2 or ElementType.U2 or ElementType.Char or ElementType.Boolean or ElementType.I4 or ElementType.U4)
        {
            if (value.Kind != "i4" || value.Data is not int number) throw new InvalidProgramException($"Known value type {value.Kind} is incompatible with {type.FullName} at {boundary}.");
            return element switch
            {
                ElementType.I1 => Converted(unchecked((sbyte)number)), ElementType.U1 => Converted(unchecked((byte)number)),
                ElementType.I2 => Converted(unchecked((short)number)), ElementType.U2 or ElementType.Char => Converted(unchecked((ushort)number)),
                ElementType.Boolean when number is not (0 or 1) => Unknown("noncanonical Boolean storage is not modeled", value.Trace),
                _ => value
            };
        }
        if (element is ElementType.I8 or ElementType.U8)
        {
            if (value.Kind != "i8") throw new InvalidProgramException($"Known value type {value.Kind} is incompatible with {type.FullName} at {boundary}.");
            return value;
        }
        if (element is ElementType.R4 or ElementType.R8)
            throw new InvalidProgramException($"Known value type {value.Kind} is incompatible with floating-point storage at {boundary}.");
        if (element == ElementType.String)
        {
            if (value.Kind is not ("string" or "null")) throw new InvalidProgramException($"Known value type {value.Kind} is incompatible with System.String at {boundary}.");
            return value;
        }
        if (element is ElementType.Object or ElementType.Class or ElementType.SZArray or ElementType.Array)
        {
            if (value.Kind is "i4" or "i8") throw new InvalidProgramException($"Unboxed integer is incompatible with reference storage at {boundary}.");
            if (value.Kind == "null" || element == ElementType.Object || value.Kind == "bytes" && element == ElementType.SZArray && type.Next.ElementType == ElementType.U1 || value.Kind == "encoding" && ModelType(type, "encoding")) return value;
            return Unknown("reference assignability is not established at " + boundary, value.Trace);
        }
        if (element is ElementType.I or ElementType.U or ElementType.Ptr or ElementType.ByRef or ElementType.ValueType && value.Kind is "string" or "bytes" or "encoding" or "null")
            throw new InvalidProgramException($"Known reference value is incompatible with {type.FullName} at {boundary}.");
        return Unknown("storage type is outside the modeled domain at " + boundary + ": " + type.FullName, value.Trace);
    }

    static Value Arithmetic(Code code, Value left, Value right)
    {
        if (left.Error is not null || right.Error is not null || left.Data is not int a || right.Data is not int b)
            return Unknown("arithmetic requires known Int32 inputs", left.Trace.Concat(right.Trace));
        int result = code switch
        {
            Code.Add => unchecked(a + b), Code.Sub => unchecked(a - b), Code.Mul => unchecked(a * b),
            Code.Xor => a ^ b, Code.And => a & b, Code.Or => a | b,
            Code.Shl => a << (b & 31), Code.Shr => a >> (b & 31), Code.Shr_Un => (int)((uint)a >> (b & 31)),
            _ => throw new ArgumentException("unsupported arithmetic")
        };
        return new("i4", result, left.Trace.Concat(right.Trace).Distinct().Order().ToArray(), left.Steps.Concat(right.Steps).Append("unchecked Int32 " + code).Distinct().Order().ToArray(), null);
    }
    static Value Unary(Code code, Value value)
    {
        if (value.Error is not null || value.Data is not int a) return Unknown("unary model requires known Int32", value.Trace);
        int result = code switch { Code.Neg => unchecked(-a), Code.Not => ~a, Code.Conv_U1 => unchecked((byte)a), Code.Conv_U2 => unchecked((ushort)a), Code.Conv_I1 => unchecked((sbyte)a), Code.Conv_I2 => unchecked((short)a), _ => throw new ArgumentException() };
        return value with { Data = result, Steps = value.Steps.Append("Int32 " + code).ToArray() };
    }
    static Value Join(Value[] values)
    {
        if (values.Length == 0) return Unknown("no producer");
        var trace = values.SelectMany(v => v.Trace).Distinct().Order().ToArray();
        if (values.Any(v => v.Error is not null)) return Unknown(string.Join("; ", values.Where(v => v.Error is not null).Select(v => v.Error).Distinct()), trace);
        var first = values[0];
        if (values.Any(v => !SameValue(v, first)))
            return Unknown("incoming producers disagree; no single constant binding", trace);
        return first with { Trace = trace, Steps = values.SelectMany(v => v.Steps).Distinct().Order().ToArray() };
    }
    static bool SameValue(Value left, Value right) => left.Kind == right.Kind && ((left.Data, right.Data) switch
    {
        (string a, string b) => string.Equals(a, b, StringComparison.Ordinal),
        (byte[] a, byte[] b) => a.AsSpan().SequenceEqual(b),
        _ => Equals(left.Data, right.Data)
    });
    static bool HasUnpairedSurrogate(string text)
    {
        for (var index = 0; index < text.Length; index++)
        {
            if (char.IsHighSurrogate(text[index]))
            {
                if (++index >= text.Length || !char.IsLowSurrogate(text[index])) return true;
            }
            else if (char.IsLowSurrogate(text[index])) return true;
        }
        return false;
    }
    sealed record Utf16Projection(string CodeUnits, int Total, int Retained, string Sha256)
    {
        public bool Complete => Total == Retained;
    }
    static Utf16Projection ProjectUtf16(string text)
    {
        var retained = Math.Min(text.Length, MaxUtf16EvidenceUnits);
        var prefix = string.Join(" ", text.Take(retained).Select(c => ((ushort)c).ToString("X4", CultureInfo.InvariantCulture)));
        // Encoding.Unicode can replace malformed UTF-16. Hash each original
        // ushort directly, streaming bounded little-endian blocks instead.
        using var hash = IncrementalHash.CreateHash(HashAlgorithmName.SHA256);
        Span<byte> block = stackalloc byte[1024];
        var used = 0;
        foreach (var codeUnit in text)
        {
            block[used++] = (byte)codeUnit;
            block[used++] = (byte)(codeUnit >> 8);
            if (used == block.Length) { hash.AppendData(block); used = 0; }
        }
        if (used != 0) hash.AppendData(block[..used]);
        return new(prefix, text.Length, retained, Convert.ToHexString(hash.GetHashAndReset()).ToLowerInvariant());
    }
    static object? EvidenceExtent(Utf16Projection? evidence) => evidence is null ? null : new { total_code_units = evidence.Total, retained_code_units = evidence.Retained, complete = evidence.Complete, sha256_utf16le = evidence.Sha256 };
    static bool FrameworkMethod(IMethod method)
    {
        return method is MemberRef member && member.Class is TypeRef type && FrameworkType(type, type.Namespace, type.Name);
    }
    // Display FullName is not a metadata identity: a dotted simple name can
    // impersonate namespace/name spelling. Admit only exact structural shapes.
    static bool FrameworkType(ITypeDefOrRef? type, string ns, string name)
    {
        if (type is not TypeRef reference || reference.Namespace != ns || reference.Name != name ||
            reference.ResolutionScope is not AssemblyRef assembly ||
            !(ns == "System" && name is "String" or "Convert" || ns == "System.Text" && name == "Encoding") ||
            !UTF8String.IsNullOrEmpty(assembly.Culture)) return false;
        var expectedToken = assembly.Name.String switch
        {
            "mscorlib" => "b77a5c561934e089",
            "System.Private.CoreLib" => "7cec85d7bea7798e",
            "System.Runtime" => "b03f5f7f11d50a3a",
            "netstandard" => "cc7b13ffcd2ddd51",
            "System.Text.Encoding" when ns == "System.Text" && name == "Encoding" => "b03f5f7f11d50a3a",
            _ => null
        };
        return expectedToken is not null && string.Equals(expectedToken,
            PublicKeyBase.ToPublicKeyToken(assembly.PublicKeyOrToken)?.ToString(), StringComparison.OrdinalIgnoreCase);
    }
    static bool ModelType(TypeSig? type, string shape) => shape switch
    {
        "string" => type is CorLibTypeSig && type.ElementType == ElementType.String,
        "char" => type is CorLibTypeSig && type.ElementType == ElementType.Char,
        "bytes" => type is SZArraySig array && array.Next is CorLibTypeSig && array.Next.ElementType == ElementType.U1,
        "encoding" => type is ClassSig cls && FrameworkType(cls.TypeDefOrRef, "System.Text", "Encoding"),
        _ => false
    };
    static bool ModelSignature(IMethod method, string ns, string owner, string name, bool hasThis, string result, params string[] parameters)
    {
        var sig = method.MethodSig;
        return method is MemberRef member && member.Class is TypeRef type && FrameworkType(type, ns, owner) && method.Name == name &&
            sig is not null && sig.CallingConvention == (hasThis ? CallingConvention.HasThis : CallingConvention.Default) &&
            sig.HasThis == hasThis && !sig.ExplicitThis && sig.GenParamCount == 0 &&
            (sig.ParamsAfterSentinel is null || sig.ParamsAfterSentinel.Count == 0) &&
            ModelType(sig.RetType, result) && sig.Params.Count == parameters.Length &&
            sig.Params.Select((p, i) => ModelType(p, parameters[i])).All(x => x);
    }
    static bool StringConcat(IMethod method) => Enumerable.Range(2, 3).Any(count =>
        ModelSignature(method, "System", "String", "Concat", false, "string", Enumerable.Repeat("string", count).ToArray()));
    static bool ByteConversion(IMethod method) =>
        ModelSignature(method, "System", "Convert", "FromBase64String", false, "bytes", "string") ||
        ModelSignature(method, "System", "Convert", "FromHexString", false, "bytes", "string");
    static bool EncodingFactory(IMethod method) => new[] { "get_UTF8", "get_ASCII", "get_Unicode" }.Any(name =>
        ModelSignature(method, "System.Text", "Encoding", name, false, "encoding"));
    static string? MethodIssue(MethodDef method)
    {
        if (!method.HasBody) return "no IL body";
        if (method.Body.HasExceptionHandlers) return "exception-region control flow is not analyzed";
        if (method.Body.Instructions.Count > MaxInstructions) return "method instruction limit reached";
        if (method.Body.Instructions.Any(i => i.OpCode.Code is Code.Jmp or Code.Calli or Code.Localloc or Code.Cpblk or Code.Initblk or Code.Cpobj or Code.Initobj or Code.Stobj or Code.Stind_I or Code.Stind_I1 or Code.Stind_I2 or Code.Stind_I4 or Code.Stind_I8 or Code.Stind_R4 or Code.Stind_R8 or Code.Stind_Ref))
            return "indirect call, jump or memory-write semantics are not modeled";
        return null;
    }
    static bool Relevant(TypeSig? type) => type?.ElementType is ElementType.String or ElementType.I4 or ElementType.U4 or ElementType.I8 or ElementType.U8 or ElementType.I2 or ElementType.U2 or ElementType.I1 or ElementType.U1 or ElementType.Char or ElementType.Boolean;
    static string Identity(MethodDef method) => $"{method.FullName} [token=0x{method.MDToken.Raw:X8};mvid={method.Module.Mvid:D}]";
    static string Offset(Instruction instruction) => $"IL_{instruction.Offset:X4}";
    static string SourceNode(DataFlowNode<Instruction> node) => node.IsExternal ? "external:" + node : $"IL_{node.Offset:X4}";
    static Value Known(string kind, object? data) => new(kind, data, Array.Empty<string>(), Array.Empty<string>(), null);
    static Value Unknown(string reason, IEnumerable<string>? trace = null) => new("unknown", null, trace?.Distinct().Order().ToArray() ?? Array.Empty<string>(), Array.Empty<string>(), reason);
    sealed record Value(string Kind, object? Data, string[] Trace, string[] Steps, string? Error);
    static string Hash(byte[] bytes) => Convert.ToHexString(SHA256.HashData(bytes)).ToLowerInvariant();
    static object FileIdentity(string path)
    {
        var bytes = File.ReadAllBytes(path);
        return new { path, sha256 = Hash(bytes), bytes = bytes.LongLength };
    }
    static object[] EngineFiles() => new[] { "Echo.dll", "Echo.ControlFlow.dll", "Echo.DataFlow.dll", "Echo.Platforms.Dnlib.dll", "dnlib.dll" }.Select(name =>
    {
        var path = Path.Combine(AppContext.BaseDirectory, name);
        var bytes = File.ReadAllBytes(path);
        return (object)new { file = name, sha256 = Hash(bytes), bytes = bytes.LongLength };
    }).ToArray();
    static void RejectLinks(string path)
    {
        for (string? current = Path.GetFullPath(path); current is not null; current = Path.GetDirectoryName(current))
        {
            try { if ((File.GetAttributes(current) & System.IO.FileAttributes.ReparsePoint) != 0) throw new IOException("Reparse paths are refused."); }
            catch (FileNotFoundException) { } catch (DirectoryNotFoundException) { }
        }
    }
    static void WriteNewJson(string output, object value)
    {
        RejectLinks(output);
        Directory.CreateDirectory(Path.GetDirectoryName(output)!);
        var temporary = Path.Combine(Path.GetDirectoryName(output)!, "." + Path.GetFileName(output) + "." + Guid.NewGuid().ToString("N") + ".tmp");
        using (var stream = new FileStream(temporary, FileMode.CreateNew, FileAccess.Write, FileShare.None))
        {
            JsonSerializer.Serialize(stream, value, new JsonSerializerOptions { WriteIndented = true });
            stream.Flush(true);
        }
        RejectLinks(output);
        File.Move(temporary, output, overwrite: false);
    }
}
#endif
