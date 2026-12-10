"""Explicitly build the bundled authored flow fixtures; never run their DLLs."""
from pathlib import Path
import argparse
import hashlib
import json
import re
import shutil
import stat
import subprocess
import time
import importlib.util

_SPEC = importlib.util.spec_from_file_location('fixture_invocation', Path(__file__).resolve().parents[1] / 'scripts' / 'invocation.py')
invocation = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(invocation)


def identity(path):
    data = path.read_bytes()
    return {'path': str(path), 'sha256': hashlib.sha256(data).hexdigest(), 'bytes': len(data)}


def reject_links(path):
    for component in (path, *path.parents):
        try:
            info = component.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & getattr(stat, 'FILE_ATTRIBUTE_REPARSE_POINT', 0x400):
            raise ValueError('Output cannot traverse a link or reparse point')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', required=True, type=Path, help='Fresh case-owned directory outside the skill; existing paths are refused')
    parser.add_argument('--dotnet', default='dotnet', help='Caller-selected trusted SDK launcher')
    parser.add_argument('--framework', default='net10.0')
    args = parser.parse_args()
    if not re.fullmatch(r'net[0-9]+\.[0-9]+', args.framework):
        parser.error('framework must be netN.N')
    skill = Path(__file__).resolve().parents[1]
    root = args.out.absolute()
    try:
        reject_links(root)
    except ValueError as exc:
        parser.error(str(exc))
    root = root.resolve()
    if root.exists() or root.is_relative_to(skill):
        parser.error('Choose a fresh output directory outside the skill package')
    sources = {
        'fixture': Path(__file__).with_name('fixtures') / 'ManagedFlowFixture.cs',
        'builder': Path(__file__).with_name('fixtures') / 'ManagedFlowAdversarial.cs.txt',
    }
    original_sources = {name: path.read_bytes() for name, path in sources.items()}
    root.mkdir(parents=True, exist_ok=False)
    artifacts = root / 'artifacts'
    artifacts.mkdir()
    config = root / 'NuGet.Config'
    config.write_text('<configuration><packageSources><clear /><add key="nuget.org" value="https://api.nuget.org/v3/index.json" /></packageSources><packageSourceMapping><packageSource key="nuget.org"><package pattern="*" /></packageSource></packageSourceMapping></configuration>\n', encoding='utf-8')
    records = []

    def run(label, command, inputs=(), outputs=()):
        result = invocation.capture_command(command, root, root, label, 120, inputs=[Path(__file__), *inputs], outputs=outputs)
        records.append(result)
        if result['status'] != 'succeeded':
            (root / 'failure.json').write_text(json.dumps({'status': 'failed', 'records': records, 'partial_outputs_preserved': True}, indent=2) + '\n', encoding='utf-8')
            raise RuntimeError(f'{label} failed; retained logs are in {root}')
        return subprocess.CompletedProcess(command, result['returncode'], (root / result['stdout']).read_bytes(), (root / result['stderr']).read_bytes())

    sdk = run('sdk-version', [args.dotnet, '--version'])
    outputs = {}
    projects = []
    for name, output_name, executable in (('fixture', 'ManagedFlowFixture', False), ('builder', 'ManagedFlowFixtureBuilder', True)):
        directory = root / 'source' / name
        directory.mkdir(parents=True)
        source = directory / 'Program.cs'
        source.write_bytes(original_sources[name])
        project = directory / (output_name + '.csproj')
        packages = '<PackageReference Include="Mono.Cecil" Version="[0.11.6]" />' if executable else ''
        project.write_text(f'<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup><OutputType>{"Exe" if executable else "Library"}</OutputType><TargetFramework>{args.framework}</TargetFramework><AssemblyName>{output_name}</AssemblyName><ImplicitUsings>enable</ImplicitUsings><Nullable>enable</Nullable><Optimize>false</Optimize><Deterministic>true</Deterministic><DebugType>none</DebugType><EnableDefaultCompileItems>false</EnableDefaultCompileItems><RestorePackagesWithLockFile>true</RestorePackagesWithLockFile></PropertyGroup><ItemGroup><Compile Include="Program.cs" />{packages}</ItemGroup></Project>\n', encoding='utf-8')
        command = [args.dotnet, 'build', str(project), '-c', 'Release', '--nologo', '-p:ImportDirectoryBuildProps=false', '-p:ImportDirectoryBuildTargets=false', '-p:ImportDirectoryPackagesProps=false', '-p:RestoreConfigFile=' + str(config)]
        run('build-' + name, command, inputs=[project, source, config], outputs=[directory / 'bin'])
        outputs[name] = directory / 'bin' / 'Release' / args.framework / (output_name + '.dll')
        projects.extend((project, source, directory / 'packages.lock.json'))
    fixture = artifacts / 'ManagedFlowFixture.dll'
    shutil.copyfile(outputs['fixture'], fixture)
    original_hash = identity(fixture)['sha256']
    adversarial = artifacts / 'ManagedFlowAdversarial.dll'
    run('generate-adversarial-metadata', [args.dotnet, str(outputs['builder']), str(fixture), str(adversarial)], inputs=[outputs['builder'].parent, fixture], outputs=[adversarial])
    if identity(fixture)['sha256'] != original_hash:
        raise RuntimeError('Authored metadata generator changed its input; preserve outputs for investigation')
    cecil = outputs['builder'].with_name('Mono.Cecil.dll')
    manifest = {
        'schema': 'xa-managed-flow-development-fixtures-v1',
        'boundary': 'The authored metadata generator executes. The resulting ordinary and adversarial fixture DLLs are only parsed; neither is target-executed. Independent from holdout benchmark inputs.',
        'framework': args.framework,
        'sdk_version': sdk.stdout.decode(errors='replace').strip(),
        'environment': {'XA_RE_FLOW_FIXTURE_DLL': str(fixture), 'XA_RE_FLOW_ADVERSARIAL_DLL': str(adversarial)},
        'fixture_files': [identity(fixture), identity(adversarial)],
        'builder_and_dependency': [identity(outputs['builder']), identity(cecil)],
        'bundled_sources': [identity(path) for path in sources.values()],
        'generated_inputs': [identity(path) for path in projects],
        'invocations': records,
        'builder_sha256': identity(Path(__file__))['sha256'],
        'regression_families': {
            'CLI storage and effective values': ['NarrowU1', 'NarrowI1', 'NarrowI2', 'NarrowChar', 'ByteStoreParameter', 'ByteCall', 'ByteReturn', 'ByteReturnCall', 'UnsignedReturn'],
            'malformed known typed/terminal flow': ['MalformedStack', 'InvalidDeadLocal', 'InvalidExtraAtReturn', 'InvalidTypedCall', 'InvalidFloatCall', 'InvalidTypedReturn', 'InvalidDeadArgument', 'InvalidDeadIntegerField', 'InvalidStringField'],
            'bounded replacement and framework decoding': ['BoundedExpansion', 'NullReplacement', 'InvalidUtf8', 'InvalidUtf16', 'Framework4InvalidUtf8', 'Framework4ValidUtf8'],
            'producer completeness and limits': ['InitialLocal', 'FakeFramework', 'Unreachable', 'Huge'],
            'UTF-16 export and exact producer comparison': ['Utf16High', 'Utf16Low', 'Utf16Mixed', 'Utf16Argument', 'Utf16FieldStore', 'Utf16HelperCall', 'Utf16TransformHigh', 'Utf16TransformSplit', 'Utf16JoinHighLow', 'Utf16JoinReplacementFirst', 'Utf16JoinThenRepair', 'Utf16AoB'],
            'valid UTF-16 and repaired-value controls': ['Utf16Pair', 'Utf16Replacement', 'Utf16Ascii', 'Utf16LiteralEscape', 'Utf16Repaired'],
            'bounded exact raw-evidence projections': ['Utf16EvidenceAtLimit', 'Utf16EvidenceOverLimit', 'Utf16EvidenceOverValueLimit', 'Method whose raw ASCII name is 65537 M bytes'],
            'structural framework identity and signature shape': ['IdentityConcatControl', 'IdentityConcatOwnerCollision', 'IdentityConcatNestedOwner', 'IdentityConcatParameterCollision', 'IdentityConcatReturnCollision', 'IdentityConcatInstance', 'IdentityConcatExplicitThis', 'IdentityConcatVarArg', 'IdentityConcatGeneric', 'IdentityConcatWrongScope', 'IdentityConcatModifier', 'IdentityEncodingControl', 'IdentityEncodingFactoryOwner', 'IdentityEncodingFactoryReturn', 'IdentityEncodingGetStringOwner', 'IdentityEncodingGetStringParameter', 'IdentityEncodingConvertOwner', 'IdentityEncodingConvertReturn', 'IdentityEncodingConvertInstance', 'IdentityEncodingFactoryInstance', 'IdentityEncodingGetStringStatic'],
        },
    }
    (root / 'fixture-manifest.json').write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'manifest': str(root / 'fixture-manifest.json'), 'environment': manifest['environment'], 'target_fixture_execution': False}, indent=2))


if __name__ == '__main__':
    main()
