using System.Globalization;
using System.Reflection;
using System.Reflection.Metadata;
using System.Reflection.Metadata.Ecma335;
using System.Security.Cryptography;
using System.Text.Json;
using ICSharpCode.Decompiler;
using ICSharpCode.Decompiler.Disassembler;
using ICSharpCode.Decompiler.Metadata;

// Authored projection over ILSpy's public static disassembler. No target loading.
if (args.Length < 3)
{
    Console.Error.WriteLine("Usage: TokenIL artifact expected-sha256 (--list | 0x06xxxxxx [...])");
    return 2;
}
try
{
    var snapshot = File.ReadAllBytes(args[0]);
    var sha256 = Convert.ToHexString(SHA256.HashData(snapshot)).ToLowerInvariant();
    if (!sha256.Equals(args[1], StringComparison.OrdinalIgnoreCase))
    {
        Console.Error.WriteLine("Artifact SHA-256 differs from the requested identity.");
        return 2;
    }
    using var file = new PEFile(args[0], new MemoryStream(snapshot, writable: false));
    var metadata = file.Metadata;
    var mvid = metadata.GetGuid(metadata.GetModuleDefinition().Mvid);
    var count = metadata.GetTableRowCount(TableIndex.MethodDef);
    if (args.Length == 3 && args[2] == "--list")
    {
        Console.WriteLine(JsonSerializer.Serialize(new { schema = "xa-token-il-v1", operation = "inventory", artifact_sha256 = sha256, mvid, method_count = count }));
        foreach (var handle in metadata.MethodDefinitions)
        {
            var definition = metadata.GetMethodDefinition(handle);
            var status = (definition.ImplAttributes & MethodImplAttributes.CodeTypeMask) != MethodImplAttributes.IL ? "unsupported_non_il_body" : definition.RelativeVirtualAddress == 0 ? "no_managed_body" : "present";
            Console.WriteLine(JsonSerializer.Serialize(new { token = $"0x{MetadataTokens.GetToken(handle):X8}", declaring_type_token = $"0x{MetadataTokens.GetToken(definition.GetDeclaringType()):X8}", name = metadata.GetString(definition.Name), body_status = status }));
        }
        return 0;
    }
    var handles = new List<MethodDefinitionHandle>();
    var tokens = new HashSet<int>();
    foreach (var selector in args[2..])
    {
        if (!selector.StartsWith("0x", StringComparison.OrdinalIgnoreCase) || selector.Length != 10 || !int.TryParse(selector.AsSpan(2), NumberStyles.HexNumber, CultureInfo.InvariantCulture, out var token) || (token & unchecked((int)0xff000000)) != 0x06000000 || (token & 0xffffff) == 0 || (token & 0xffffff) > count || !tokens.Add(token))
        {
            Console.Error.WriteLine("Every selector must be a distinct valid MethodDef token in the requested artifact.");
            return 2;
        }
        handles.Add(MetadataTokens.MethodDefinitionHandle(token & 0xffffff));
    }
    Console.WriteLine("// schema=xa-token-il-v1; operation=selected-il");
    Console.WriteLine("// artifact_sha256=" + sha256);
    Console.WriteLine("// mvid=" + mvid);
    Console.WriteLine("// selected_methods=" + handles.Count + "; total_methods=" + count);
    var noBody = 0;
    foreach (var handle in handles)
    {
        var definition = metadata.GetMethodDefinition(handle);
        var unsupported = (definition.ImplAttributes & MethodImplAttributes.CodeTypeMask) != MethodImplAttributes.IL;
        var absent = definition.RelativeVirtualAddress == 0 || unsupported;
        if (absent) noBody++;
        Console.WriteLine("// token=0x" + MetadataTokens.GetToken(handle).ToString("X8") + "; body_status=" + (unsupported ? "unsupported_non_il_body" : absent ? "no_managed_body" : "present"));
        if (unsupported)
            Console.WriteLine("// implementation_attributes=0x" + ((int)definition.ImplAttributes).ToString("X4") + "; rva=0x" + definition.RelativeVirtualAddress.ToString("X8"));
        else
        {
            var disassembler = new ReflectionDisassembler(new PlainTextOutput(Console.Out), CancellationToken.None);
            disassembler.DisassembleMethod(file, handle);
        }
        Console.WriteLine();
    }
    Console.WriteLine("// completed_methods=" + handles.Count + "; no_managed_body=" + noBody);
    return noBody == 0 ? 0 : 3;
}
catch (Exception ex)
{
    Console.Error.WriteLine(ex.GetType().Name + ": " + ex.Message);
    return 2;
}
