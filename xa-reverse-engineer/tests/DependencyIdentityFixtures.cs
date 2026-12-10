using Mono.Cecil;
using Mono.Cecil.Cil;

// Owned metadata-only fixtures. Execute this generator, never its output DLLs.
var root = args[0];
Directory.CreateDirectory(root);
var dependency = AssemblyDefinition.CreateAssembly(new AssemblyNameDefinition("IdentityPolicy", new Version(1, 0, 0, 0)), "IdentityPolicy", ModuleKind.Dll);
var dm = dependency.MainModule;
TypeDefinition Define(string ns, string name, TypeDefinition? parent = null)
{
    var type = new TypeDefinition(ns, name, parent is null ? TypeAttributes.Public : TypeAttributes.NestedPublic, dm.TypeSystem.Object);
    if (parent is null) dm.Types.Add(type); else parent.NestedTypes.Add(type);
    return type;
}
MethodDefinition Method(TypeDefinition owner, string name, TypeReference result, params TypeReference[] parameters)
{
    var method = new MethodDefinition(name, MethodAttributes.Public | MethodAttributes.Static, result);
    foreach (var type in parameters) method.Parameters.Add(new ParameterDefinition(type));
    method.Body.Instructions.Add(Instruction.Create(OpCodes.Ldnull));
    if (result.MetadataType == MetadataType.Void) method.Body.Instructions.Add(Instruction.Create(OpCodes.Pop));
    method.Body.Instructions.Add(Instruction.Create(OpCodes.Ret));
    owner.Methods.Add(method);
    return method;
}
var dotted = Define("A.B", "C");
Method(dotted, "Target", dm.TypeSystem.Void);
var outer = Define("N", "Outer");
var nested = Define("", "Inner", outer);
Method(nested, "Target", dm.TypeSystem.Void);
var sink = Define("", "Sink");
Method(sink, "Parameter", dm.TypeSystem.Void, dotted);
Method(sink, "Return", dotted);
Method(sink, "NestedParameter", dm.TypeSystem.Void, nested);
sink.Fields.Add(new FieldDefinition("Value", FieldAttributes.Public | FieldAttributes.Static, dotted));
// A generic nested owner and a generic method preserve position-based matching.
var genericOuter = Define("N", "Generic`1");
genericOuter.GenericParameters.Add(new GenericParameter("T", genericOuter));
var genericNested = Define("", "Child`1", genericOuter);
genericNested.GenericParameters.Add(new GenericParameter("T", genericNested));
genericNested.GenericParameters.Add(new GenericParameter("U", genericNested));
var genericMethod = Method(genericNested, "Echo", dm.TypeSystem.Object);
var gp = new GenericParameter("V", genericMethod);
genericMethod.GenericParameters.Add(gp);
genericMethod.ReturnType = gp;
genericMethod.Parameters.Add(new ParameterDefinition(gp));
genericMethod.Body.Instructions.Clear();
genericMethod.Body.Instructions.Add(Instruction.Create(OpCodes.Ldarg_0));
genericMethod.Body.Instructions.Add(Instruction.Create(OpCodes.Ret));
dependency.Write(Path.Combine(root, "IdentityPolicy.dll"));

foreach (var control in new[] { false, true })
{
    var assembly = AssemblyDefinition.CreateAssembly(new AssemblyNameDefinition(control ? "IdentityControl" : "IdentityCollision", new Version(1, 0, 0, 0)), "Input", ModuleKind.Dll);
    var m = assembly.MainModule;
    var scope = new AssemblyNameReference("IdentityPolicy", new Version(1, 0, 0, 0));
    m.AssemblyReferences.Add(scope);
    var entry = new TypeDefinition("", "Entry", TypeAttributes.Public, m.TypeSystem.Object);
    m.Types.Add(entry);
    var run = new MethodDefinition("Run", MethodAttributes.Public | MethodAttributes.Static, m.TypeSystem.Void);
    entry.Methods.Add(run);
    var correct = new TypeReference("A.B", "C", m, scope);
    var split = control ? correct : new TypeReference("A", "B.C", m, scope);
    var correctNested = new TypeReference("", "Inner", m, scope) { DeclaringType = new TypeReference("N", "Outer", m, scope) };
    var splitNested = control ? correctNested : new TypeReference("N", "Outer/Inner", m, scope);
    void Call(string name, TypeReference owner, TypeReference result, params TypeReference[] parameters)
    {
        var method = new MethodReference(name, result, owner) { HasThis = false };
        foreach (var type in parameters) { method.Parameters.Add(new ParameterDefinition(type)); run.Body.Instructions.Add(Instruction.Create(OpCodes.Ldnull)); }
        run.Body.Instructions.Add(Instruction.Create(OpCodes.Call, method));
        if (result.MetadataType != MetadataType.Void) run.Body.Instructions.Add(Instruction.Create(OpCodes.Pop));
    }
    Call("Target", split, m.TypeSystem.Void);
    Call("Target", splitNested, m.TypeSystem.Void);
    var sinkRef = new TypeReference("", "Sink", m, scope);
    Call("Parameter", sinkRef, m.TypeSystem.Void, split);
    Call("Return", sinkRef, split);
    Call("NestedParameter", sinkRef, m.TypeSystem.Void, splitNested);
    // Signature CLASS and VALUETYPE markers are not interchangeable, even with
    // the same namespace, name and assembly scope.
    var marked = new TypeReference("A.B", "C", m, scope, !control);
    Call("Parameter", sinkRef, m.TypeSystem.Void, marked);
    Call("Return", sinkRef, marked);
    var field = new FieldReference("Value", split, sinkRef);
    run.Body.Instructions.Add(Instruction.Create(OpCodes.Ldsfld, field));
    run.Body.Instructions.Add(Instruction.Create(OpCodes.Pop));
    // A declared but differently scoped signature must never match.
    var otherScope = new AssemblyNameReference("OtherPolicy", new Version(1, 0, 0, 0));
    m.AssemblyReferences.Add(otherScope);
    Call("Parameter", sinkRef, m.TypeSystem.Void, new TypeReference("A.B", "C", m, otherScope));
    // Preserve a genuine nested generic method reference in both inputs.
    var genericOwner = new TypeReference("", "Child`1", m, scope) { DeclaringType = new TypeReference("N", "Generic`1", m, scope) };
    genericOwner.GenericParameters.Add(new GenericParameter("T", genericOwner));
    genericOwner.GenericParameters.Add(new GenericParameter("U", genericOwner));
    var echo = new MethodReference("Echo", m.TypeSystem.Object, genericOwner) { HasThis = false };
    var vp = new GenericParameter("V", echo);
    echo.GenericParameters.Add(vp); echo.ReturnType = vp; echo.Parameters.Add(new ParameterDefinition(vp));
    var constructed = new GenericInstanceMethod(echo); constructed.GenericArguments.Add(m.TypeSystem.String);
    run.Body.Instructions.Add(Instruction.Create(OpCodes.Ldnull));
    run.Body.Instructions.Add(Instruction.Create(OpCodes.Call, constructed));
    run.Body.Instructions.Add(Instruction.Create(OpCodes.Pop));
    run.Body.Instructions.Add(Instruction.Create(OpCodes.Ret));
    assembly.Write(Path.Combine(root, (control ? "IdentityControl" : "IdentityCollision") + ".dll"));
}
