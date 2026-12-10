"""Build only the bundled authored dependency fixtures after explicit invocation."""
from pathlib import Path
import hashlib
import json
import shutil
import subprocess
import time
import argparse
import re
import stat
import importlib.util
from xml.sax.saxutils import escape

_SPEC = importlib.util.spec_from_file_location('dependency_invocation', Path(__file__).resolve().parents[1] / 'scripts' / 'invocation.py')
invocation = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(invocation)

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--out', type=Path, required=True, help='New case-owned directory; existing paths are refused')
parser.add_argument('--dotnet', default='dotnet', help='Caller-selected trusted SDK launcher')
parser.add_argument('--framework', default='net10.0')
parser.add_argument('--cecil', type=Path, help='Explicit reviewed Mono.Cecil.dll for owned metadata-identity fixtures; omitted fixtures are reported as skipped by tests')
args = parser.parse_args()
if not re.fullmatch(r'net[0-9]+\.[0-9]+', args.framework):
    parser.error('Expected an explicit netN.N target framework')
ROOT = args.out.absolute()
for component in [*reversed(ROOT.parents), ROOT]:
    if component.is_symlink() or component.exists() and getattr(component.lstat(), 'st_file_attributes', 0) & getattr(stat, 'FILE_ATTRIBUTE_REPARSE_POINT', 0x400):
        parser.error('Output cannot traverse a link or reparse point')
if ROOT.exists():
    parser.error('Output already exists; choose a new case-owned directory')
ROOT.mkdir(parents=True, exist_ok=False)
SOURCE = ROOT / 'source'
UNIVERSES = ROOT / 'universes'
SOURCE.mkdir()
UNIVERSES.mkdir()
(ROOT / 'NuGet.Config').write_text('<configuration><packageSources><clear /></packageSources></configuration>\n', encoding='utf-8')
records = []


def run(label, argv, inputs=(), outputs=()):
    result = invocation.capture_command(argv, ROOT, ROOT, label, 120, inputs=[Path(__file__), *inputs], outputs=outputs)
    records.append(result)
    if result['status'] != 'succeeded':
        raise RuntimeError(f'{label} failed; private invocation and partial output retained in {ROOT}')
    return subprocess.CompletedProcess(argv, result['returncode'], (ROOT / result['stdout']).read_text(encoding='utf-8-sig', errors='replace'), (ROOT / result['stderr']).read_text(encoding='utf-8-sig', errors='replace'))


sdk_probe = run('sdk-version', [args.dotnet, '--version'])


def project(folder, assembly, version, source, references=()):
    directory = SOURCE / folder
    directory.mkdir(exist_ok=True)
    (directory / 'Fixture.cs').write_text(source, encoding='utf-8')
    reference_xml = ''
    for reference in references:
        name, path, *aliases = reference
        alias_xml = f'<Aliases>{escape(aliases[0])}</Aliases>' if aliases else ''
        reference_xml += f'<Reference Include="{name}"><HintPath>{escape(str(path))}</HintPath>{alias_xml}</Reference>'
    (directory / (folder + '.csproj')).write_text(f'<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup><TargetFramework>{args.framework}</TargetFramework><AssemblyName>{assembly}</AssemblyName><AssemblyVersion>{version}</AssemblyVersion><Version>{version}</Version><Nullable>enable</Nullable><Deterministic>true</Deterministic><DebugType>none</DebugType></PropertyGroup><ItemGroup>{reference_xml}</ItemGroup></Project>\n', encoding='utf-8')
    argv = [args.dotnet, 'build', str(directory / (folder + '.csproj')), '-c', 'Release', '--nologo', '-p:ImportDirectoryBuildProps=false', '-p:ImportDirectoryBuildTargets=false', '-p:ImportDirectoryPackagesProps=false']
    run('build-' + folder, argv, inputs=[directory / (folder + '.csproj'), directory / 'Fixture.cs', ROOT / 'NuGet.Config', *[reference[1] for reference in references]], outputs=[directory / 'bin'])
    output = directory / 'bin' / 'Release' / args.framework / (assembly + '.dll')
    return output


leaf = project('leaf', 'LeafPolicy', '2.0.0.0', 'namespace LeafPolicy; public static class Leaf { public static string Label(int value) => value == 0 ? "alpha" : "beta"; }')
policy_source = 'namespace ClosedPolicy; public static class Policy { public static int Counter = 7; public static string Select(int value) => LeafPolicy.Leaf.Label(value); public static T Wrap<T>(T value) => value; }'
policy = project('policy', 'ClosedPolicy', '1.2.0.0', policy_source, [('LeafPolicy', leaf)])
variant = project('variant', 'ClosedPolicy', '1.2.0.0', policy_source.replace('Counter = 7', 'Counter = 9'), [('LeafPolicy', leaf)])
version = project('version', 'ClosedPolicy', '9.0.0.0', policy_source, [('LeafPolicy', leaf)])
wrong_type = project('wrong_type', 'ClosedPolicy', '1.2.0.0', 'namespace ClosedPolicy; public static class Other { public static string Select(int value) => "other"; }')
wrong_member = project('wrong_member', 'ClosedPolicy', '1.2.0.0', 'namespace ClosedPolicy; public static class Policy { public static int Counter = 7; public static string Select(string value) => value; public static T Wrap<T>(T value) => value; }')
implementation = project('implementation', 'ImplementationPolicy', '3.0.0.0', policy_source, [('LeafPolicy', leaf)])
forwarder = project('forwarder', 'ClosedPolicy', '1.2.0.0', '[assembly: System.Runtime.CompilerServices.TypeForwardedTo(typeof(ClosedPolicy.Policy))]', [('ImplementationPolicy', implementation)])
bridge = project('bridge', 'ClosedBridge', '1.0.0.0', '''using System.Reflection;
using System.Runtime.InteropServices;
namespace ClosedBridge;
public static class Bridge {
 public static string Use(int value) => ClosedPolicy.Policy.Select(value);
 public static int ReadCounter() => ClosedPolicy.Policy.Counter;
 public static int UseGeneric() => ClosedPolicy.Policy.Wrap<int>(4);
 public static Assembly Dynamic(string name) => Assembly.Load(name);
 [DllImport("OwnedNative")] public static extern int Native(int value);
}
''', [('ClosedPolicy', policy)])
lookalike_source = 'namespace System.Reflection { public static class Assembly { public static int Load() => 73; } }'
local_lookalike = project('local_lookalike', 'LocalLookalike', '1.0.0.0', lookalike_source + ' namespace LocalLookalike { public static class Probe { public static int Use() => System.Reflection.Assembly.Load(); } }')
lookalike_library = project('lookalike_library', 'OwnedLookalikeLibrary', '2.3.4.5', lookalike_source)
external_lookalike = project('external_lookalike', 'ExternalLookalike', '1.0.0.0', 'extern alias impostor; public static class Probe { public static int Use() => impostor::System.Reflection.Assembly.Load(); }', [('OwnedLookalikeLibrary', lookalike_library, 'impostor')])
cases = {}
assignments = {
    'full': [bridge, policy, leaf],
    'missing': [bridge],
    'transitive_gap': [bridge, policy],
    'incompatible': [bridge, version, leaf],
    'wrong_type': [bridge, wrong_type],
    'wrong_member': [bridge, wrong_member],
    'forwarder': [bridge, forwarder, implementation, leaf],
    'ambiguous': [bridge, policy, leaf],
    'aliases': [bridge, policy, leaf],
    'malformed': [bridge, policy, leaf],
    'local_lookalike': [local_lookalike],
    'external_lookalike': [external_lookalike, lookalike_library],
}
for name, files in assignments.items():
    root = UNIVERSES / name
    root.mkdir(exist_ok=True)
    for file in files:
        shutil.copy2(file, root / file.name)
    if name == 'ambiguous':
        (root / 'alternate').mkdir(exist_ok=True)
        shutil.copy2(variant, root / 'alternate' / 'different-file-name.dll')
    elif name == 'aliases':
        (root / 'copies').mkdir(exist_ok=True)
        shutil.copy2(policy, root / 'copies' / 'not-the-assembly-name.dll')
    elif name == 'malformed':
        (root / 'Broken.dll').write_bytes(b'not a managed assembly')
        (root / 'ClosedBridge.runtimeconfig.json').write_text('{"runtimeOptions":{},"runtimeOptions":{}}', encoding='utf-8')
    elif name == 'full':
        (root / 'ClosedBridge.runtimeconfig.json').write_text('{"runtimeOptions":{"tfm":"net10.0","framework":{"name":"Microsoft.NETCore.App","version":"10.0.0"}}}', encoding='utf-8')
    cases[name] = {'root': str(root), 'input': str(root / files[0].name)}
if args.cecil:
    cecil = args.cecil.resolve(strict=True)
    generator = SOURCE / 'identity_generator'
    generator.mkdir()
    shutil.copy2(Path(__file__).with_name('DependencyIdentityFixtures.cs'), generator / 'Fixture.cs')
    project_path = generator / 'IdentityGenerator.csproj'
    project_path.write_text(f'<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup><OutputType>Exe</OutputType><TargetFramework>{args.framework}</TargetFramework><ImplicitUsings>enable</ImplicitUsings><Nullable>enable</Nullable><EnableDefaultCompileItems>false</EnableDefaultCompileItems></PropertyGroup><ItemGroup><Compile Include="Fixture.cs" /><Reference Include="Mono.Cecil"><HintPath>{escape(str(cecil))}</HintPath></Reference></ItemGroup></Project>\n', encoding='utf-8')
    generated = UNIVERSES / 'identity'
    for label, argv in [('build', [args.dotnet, 'build', str(project_path), '-c', 'Release', '--nologo', '-p:ImportDirectoryBuildProps=false', '-p:ImportDirectoryBuildTargets=false', '-p:ImportDirectoryPackagesProps=false']), ('generate', [args.dotnet, str(generator / 'bin' / 'Release' / args.framework / 'IdentityGenerator.dll'), str(generated)])]:
        run('identity-' + label, argv, inputs=[project_path, generator / 'Fixture.cs', cecil] if label == 'build' else [generator / 'bin'], outputs=[generator / 'bin'] if label == 'build' else [generated])
    for name, filename in [('identity_collision', 'IdentityCollision.dll'), ('identity_control', 'IdentityControl.dll')]:
        cases[name] = {'root': str(generated), 'input': str(generated / filename)}
manifest = {'schema_version': 1, 'boundary': 'Owned development fixtures compiled but never target-executed; independent from holdout corpus.', 'cases': cases, 'files': [{'path': str(path), 'sha256': hashlib.sha256(path.read_bytes()).hexdigest(), 'bytes': path.stat().st_size} for path in sorted(UNIVERSES.rglob('*')) if path.is_file()], 'builds': records, 'sdk_version': sdk_probe.stdout.strip(), 'framework': args.framework, 'builder_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(), 'authored_sources': [{'path': str(path), 'sha256': hashlib.sha256(path.read_bytes()).hexdigest()} for path in sorted(SOURCE.rglob('*')) if path.is_file() and path.suffix in {'.cs', '.csproj'} and 'obj' not in path.parts]}
(ROOT / 'fixture-manifest.json').write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
print(json.dumps({'cases': len(cases), 'files': len(manifest['files']), 'builds': len(records), 'manifest': str(ROOT / 'fixture-manifest.json')}, indent=2))
