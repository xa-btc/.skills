#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path
from typing import Sequence


_CAPTURE_SPEC = importlib.util.spec_from_file_location("xa_scaffold_invocation", Path(__file__).with_name("invocation.py"))
invocation = importlib.util.module_from_spec(_CAPTURE_SPEC)
_CAPTURE_SPEC.loader.exec_module(invocation)

SCAFFOLDER_VERSION = "2.4.0"
DEFAULT_FRAMEWORK = "net10.0"
FRAMEWORK_RE = re.compile(r"^net(?P<major>\d+)\.(?P<minor>\d+)$")
SDK_LINE_RE = re.compile(r"^\s*(?P<major>\d+)\.(?P<minor>\d+)\.")
PROJECT_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_.-]*$")

PROJECT_TEMPLATE = """<Project Sdk="Microsoft.NET.Sdk">
  <PropertyGroup>
    <OutputType>Exe</OutputType>
    <TargetFramework>__TARGET_FRAMEWORK__</TargetFramework>
    <ImplicitUsings>enable</ImplicitUsings>
    <Nullable>enable</Nullable>
    <Deterministic>true</Deterministic>
    <EnableDefaultCompileItems>false</EnableDefaultCompileItems>
  </PropertyGroup>
  <ItemGroup>
    <Compile Include="Program.cs" />
    <Compile Include="ManagedDependencies.cs" />
    <Compile Include="ManagedFlow.cs" />
    <PackageReference Include="Mono.Cecil" Version="[0.11.6]" />
  </ItemGroup>
</Project>
"""

PROGRAM_TEMPLATE = r'''using System.Globalization;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Text.RegularExpressions;
using Mono.Cecil;
using Mono.Cecil.Cil;

if (args.Length > 0 && args[0] == "dependencies")
    return ManagedDependencies.Run(args[1..]);
if (args.Length > 0 && args[0] == "flow")
{
#if MANAGED_FLOW
    return ManagedFlow.Run(args[1..]);
#else
    Console.Error.WriteLine("The flow operation requires an authored probe generated with --with-flow.");
    return 2;
#endif
}

const string SchemaVersion = "2.0";
const string ScannerVersion = "2.3.0";
const string PublicationProtocol = "xa-sigprobe-output-set-v1";
const int SinkWindow = 16;

Options options;
try
{
    options = ParseOptions(args);
}
catch (ArgumentException ex)
{
    Console.Error.WriteLine(ex.Message);
    PrintUsage();
    return 2;
}

if (options.Help)
{
    PrintUsage();
    return 0;
}

if (options.VerifyManifest is not null)
{
    if (options.Root is not null || options.ManifestOutput is not null || options.PackageKey is not null || options.ObservedAt is not null)
    {
        Console.Error.WriteLine("Verification accepts only --verify-manifest, --out and optional --errors-out.");
        return 2;
    }
    return VerifyOutputSet(options.VerifyManifest, options.Output, options.ErrorsOutput);
}

if (string.IsNullOrWhiteSpace(options.Root) || string.IsNullOrWhiteSpace(options.Output))
{
    Console.Error.WriteLine("Explicit --root and --out are required; output must be outside the input tree.");
    return 2;
}
var root = Path.GetFullPath(options.Root);
if (!Directory.Exists(root))
{
    Console.Error.WriteLine($"Input root does not exist: {root}");
    return 2;
}

var output = Path.GetFullPath(options.Output);
var outputDirectory = Path.GetDirectoryName(output)!;
var outputStem = Path.GetFileNameWithoutExtension(output);
var errorsOutput = Path.GetFullPath(options.ErrorsOutput ?? Path.Combine(outputDirectory, $"{outputStem} Errors.csv"));
var manifestOutput = Path.GetFullPath(options.ManifestOutput ?? Path.Combine(outputDirectory, $"{outputStem}.manifest.json"));
var distinctOutputs = new HashSet<string>(StringComparer.OrdinalIgnoreCase) { output, errorsOutput, manifestOutput };
if (distinctOutputs.Count != 3)
{
    Console.Error.WriteLine("--out, --errors-out, and --manifest-out must be different files.");
    return 2;
}

try
{
    RejectReparsePath(root);
    foreach (var destination in distinctOutputs)
        ValidateOutput(root, destination);
}
catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or ArgumentException)
{
    Console.Error.WriteLine($"Path preflight refused: {ex.Message}");
    return 2;
}

var packageKey = options.PackageKey ?? new DirectoryInfo(root).Name;
if (string.IsNullOrWhiteSpace(packageKey))
    packageKey = "root";

string observedAt;
try
{
    observedAt = NormalizeObservedAt(options.ObservedAt);
}
catch (ArgumentException ex)
{
    Console.Error.WriteLine(ex.Message);
    return 2;
}

var excludedDirectories = new HashSet<string>(StringComparer.OrdinalIgnoreCase)
{
    ".git",
    "backups",
    "bin",
    "github_release",
    "obj",
    "Plugin References",
    "Previous Releases",
};
List<string> dlls;
try
{
    dlls = EnumerateDlls(root, excludedDirectories)
        .Where(path => !HasExcludedDirectory(root, path, excludedDirectories))
        .OrderBy(path => Relative(root, path), StringComparer.OrdinalIgnoreCase)
        .ThenBy(path => Relative(root, path), StringComparer.Ordinal)
        .ToList();
}
catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
{
    Console.Error.WriteLine($"Input enumeration refused: {ex.Message}");
    return 2;
}

if (dlls.Count == 0)
{
    Console.Error.WriteLine($"No DLL files found under {root}");
    return 2;
}

var artifacts = new List<Artifact>();
var rawRows = new List<RawRow>();
var diagnostics = new List<Diagnostic>();

foreach (var dll in dlls)
{
    var assembly = Relative(root, dll);
    string artifactSha256;
    byte[] snapshot;
    try
    {
        RejectReparsePath(dll);
        snapshot = File.ReadAllBytes(dll);
        artifactSha256 = Convert.ToHexString(SHA256.HashData(snapshot)).ToLowerInvariant();
        artifacts.Add(new Artifact(assembly, artifactSha256, snapshot.LongLength));
    }
    catch (Exception ex)
    {
        diagnostics.Add(new Diagnostic("", assembly, "artifact-hash", ex.GetType().Name, OneLine(ex.GetBaseException().Message)));
        continue;
    }

    ScanDll(snapshot, assembly, artifactSha256, rawRows, diagnostics);
    try
    {
        if (Sha256File(dll) != artifactSha256)
            diagnostics.Add(new Diagnostic(artifactSha256, assembly, "artifact-freshness", "InputChanged", "Input changed after the immutable scan snapshot."));
    }
    catch (Exception ex)
    {
        diagnostics.Add(new Diagnostic(artifactSha256, assembly, "artifact-freshness", ex.GetType().Name, "Input could not be rechecked after the immutable scan snapshot."));
    }
}

var sortedArtifacts = artifacts
    .OrderBy(row => row.Assembly, StringComparer.Ordinal)
    .ThenBy(row => row.Sha256, StringComparer.Ordinal)
    .ThenBy(row => row.Size)
    .ToList();
var captureId = ComputeCaptureId(packageKey, sortedArtifacts);

var concreteRows = rawRows
    .Where(row => row.ValueKind == "aob" && FullAobRegex().IsMatch(row.Value))
    .Distinct()
    .OrderBy(row => row.Assembly, StringComparer.Ordinal)
    .ThenBy(row => row.TypeName, StringComparer.Ordinal)
    .ThenBy(row => row.Member, StringComparer.Ordinal)
    .ThenBy(row => row.Method, StringComparer.Ordinal)
    .ThenBy(row => row.IlOffset, StringComparer.Ordinal)
    .ThenBy(row => row.Value, StringComparer.Ordinal)
    .ThenBy(row => row.DiscoveryMethod, StringComparer.Ordinal)
    .ThenBy(row => row.SourceLocator, StringComparer.Ordinal)
    .ThenBy(row => row.Detail, StringComparer.Ordinal)
    .Select(row => ToEvidenceRow(captureId, row))
    .ToList();

var sortedDiagnostics = diagnostics
    .Distinct()
    .OrderBy(row => row.Assembly, StringComparer.Ordinal)
    .ThenBy(row => row.Stage, StringComparer.Ordinal)
    .ThenBy(row => row.ErrorType, StringComparer.Ordinal)
    .ThenBy(row => row.Message, StringComparer.Ordinal)
    .ToList();

try
{
    var inventoryIdentity = WriteEvidenceCsv(output, captureId, packageKey, concreteRows);
    var diagnosticsIdentity = WriteDiagnosticsCsv(errorsOutput, captureId, packageKey, sortedDiagnostics);

    ValidatePublishedOutput(output, inventoryIdentity);
    ValidatePublishedOutput(errorsOutput, diagnosticsIdentity);
    var manifest = new
    {
        schema_version = SchemaVersion,
        scanner_version = ScannerVersion,
        publication_protocol = PublicationProtocol,
        output_set_status = "committed",
        scan_status = sortedDiagnostics.Count == 0 ? "no_diagnostics" : "diagnostics",
        scan_exit_code = sortedDiagnostics.Count == 0 ? 0 : 1,
        capture_id = captureId,
        package_key = packageKey,
        observed_at_utc = observedAt,
        scanner_options = new
        {
            aob_min_tokens = 5,
            il_sink_window = SinkWindow,
            runtime_reflection = false,
            excluded_directories = excludedDirectories.OrderBy(value => value, StringComparer.Ordinal).ToArray(),
        },
        artifact_count = sortedArtifacts.Count,
        concrete_aob_rows = concreteRows.Count,
        diagnostic_rows = sortedDiagnostics.Count,
        artifacts = sortedArtifacts.Select(row => new
        {
            path = row.Assembly,
            sha256 = row.Sha256,
            size = row.Size,
        }).ToArray(),
        outputs = new
        {
            inventory = new { file = Path.GetFileName(output), relative_path = Relative(Path.GetDirectoryName(manifestOutput)!, output), sha256 = inventoryIdentity.Sha256, bytes = inventoryIdentity.Size, rows = concreteRows.Count },
            diagnostics = new { file = Path.GetFileName(errorsOutput), relative_path = Relative(Path.GetDirectoryName(manifestOutput)!, errorsOutput), sha256 = diagnosticsIdentity.Sha256, bytes = diagnosticsIdentity.Size, rows = sortedDiagnostics.Count },
        },
    };
    WriteJson(manifestOutput, manifest);
}
catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or ArgumentException)
{
    Console.Error.WriteLine($"output_set=incomplete; publication refused: {ex.Message}");
    Console.Error.WriteLine("Earlier CSVs or temporary files may remain; preserve them and select fresh destinations. A valid commit manifest is required.");
    return 2;
}

Console.WriteLine("output_set=committed");
Console.WriteLine($"scan_status={(sortedDiagnostics.Count == 0 ? "no_diagnostics" : "diagnostics")}");
Console.WriteLine($"capture_id={captureId}");
Console.WriteLine($"artifacts={sortedArtifacts.Count}");
Console.WriteLine($"concrete_aob_rows={concreteRows.Count}");
Console.WriteLine($"diagnostic_rows={sortedDiagnostics.Count}");
Console.WriteLine($"inventory={output}");
Console.WriteLine($"diagnostics={errorsOutput}");
Console.WriteLine($"manifest={manifestOutput}");
return sortedDiagnostics.Count == 0 ? 0 : 1;

static Options ParseOptions(string[] values)
{
    string? root = null;
    string? output = null;
    string? errorsOutput = null;
    string? manifestOutput = null;
    string? packageKey = null;
    string? observedAt = null;
    string? verifyManifest = null;
    var help = false;

    for (var index = 0; index < values.Length; index++)
    {
        var arg = values[index];
        if (arg is "--help" or "-h")
        {
            help = true;
            continue;
        }

        if (arg is not ("--root" or "--out" or "--errors-out" or "--manifest-out" or "--package-key" or "--observed-at" or "--verify-manifest"))
            throw new ArgumentException($"Unknown argument: {arg}");
        if (index + 1 >= values.Length)
            throw new ArgumentException($"Missing value for {arg}");

        var value = values[++index];
        switch (arg)
        {
            case "--root": root = value; break;
            case "--out": output = value; break;
            case "--errors-out": errorsOutput = value; break;
            case "--manifest-out": manifestOutput = value; break;
            case "--package-key": packageKey = value; break;
            case "--observed-at": observedAt = value; break;
            case "--verify-manifest": verifyManifest = value; break;
        }
    }

    return new Options(root, output, errorsOutput, manifestOutput, packageKey, observedAt, verifyManifest, help);
}

static void PrintUsage()
{
    Console.WriteLine(
        "Usage: SigProbe --root PATH --out CSV [--package-key KEY] " +
        "[--errors-out CSV] [--manifest-out JSON] [--observed-at ISO8601]");
    Console.WriteLine("Verify: SigProbe --verify-manifest JSON --out CSV [--errors-out CSV]");
    Console.WriteLine("Verification reads only caller-selected files. Exit 0: verified/no diagnostics; 1: committed scan diagnostics; 2: invalid or incomplete output set.");
    Console.WriteLine("The manifest commits two separately published CSVs; it is not an atomic multi-file transaction or semantic-completeness claim.");
    Console.WriteLine("Static analysis only. This scaffold never loads or initializes target assemblies.");
    Console.WriteLine("Additional static operations: dependencies --help; flow --help (requires --with-flow at generation).");
}

static void ValidatePublishedOutput(string path, OutputIdentity expected)
{
    RejectReparsePath(path);
    using var stream = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.Read);
    if (stream.Length != expected.Size || Convert.ToHexString(SHA256.HashData(stream)).ToLowerInvariant() != expected.Sha256)
        throw new IOException("Published output differs from the scanner's written bytes.");
}

static int VerifyOutputSet(string suppliedManifest, string? suppliedOutput, string? suppliedErrors)
{
    try
    {
        if (string.IsNullOrWhiteSpace(suppliedManifest) || string.IsNullOrWhiteSpace(suppliedOutput))
            throw new ArgumentException("Verification requires explicit --verify-manifest and --out paths.");
        var manifestPath = Path.GetFullPath(suppliedManifest);
        var inventoryPath = Path.GetFullPath(suppliedOutput);
        var diagnosticsPath = Path.GetFullPath(suppliedErrors ?? Path.Combine(Path.GetDirectoryName(inventoryPath)!, $"{Path.GetFileNameWithoutExtension(inventoryPath)} Errors.csv"));
        if (new HashSet<string>(StringComparer.OrdinalIgnoreCase) { manifestPath, inventoryPath, diagnosticsPath }.Count != 3)
            throw new ArgumentException("Manifest and CSV files must be distinct.");
        // Manifest data never chooses a path to read. Only these explicit inputs do.
        foreach (var path in new[] { manifestPath, inventoryPath, diagnosticsPath }) RejectReparsePath(path);
        using var document = JsonDocument.Parse(File.ReadAllBytes(manifestPath));
        var manifest = document.RootElement;
        if (manifest.GetProperty("schema_version").GetString() != SchemaVersion ||
            manifest.GetProperty("publication_protocol").GetString() != PublicationProtocol ||
            manifest.GetProperty("output_set_status").GetString() != "committed")
            throw new ArgumentException("Manifest is not a recognized committed output set; legacy manifests need their original manual checks.");
        var diagnosticRows = manifest.GetProperty("diagnostic_rows").GetInt32();
        var inventoryRows = manifest.GetProperty("concrete_aob_rows").GetInt32();
        var scanStatus = manifest.GetProperty("scan_status").GetString();
        var scanExitCode = manifest.GetProperty("scan_exit_code").GetInt32();
        if (diagnosticRows < 0 || inventoryRows < 0 ||
            scanStatus != (diagnosticRows == 0 ? "no_diagnostics" : "diagnostics") ||
            scanExitCode != (diagnosticRows == 0 ? 0 : 1))
            throw new ArgumentException("Manifest scan status and counts are inconsistent.");
        var outputs = manifest.GetProperty("outputs");
        var manifestDirectory = Path.GetDirectoryName(manifestPath)!;
        VerifyOutputRecord(outputs.GetProperty("inventory"), inventoryPath, manifestDirectory, inventoryRows);
        VerifyOutputRecord(outputs.GetProperty("diagnostics"), diagnosticsPath, manifestDirectory, diagnosticRows);
        Console.WriteLine("output_set=verified");
        Console.WriteLine($"scan_status={scanStatus}");
        Console.WriteLine($"scan_exit_code={scanExitCode}");
        Console.WriteLine("boundary=output byte identity only; source freshness, semantic coverage and runtime validity are not established");
        return scanExitCode;
    }
    catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or ArgumentException or JsonException or KeyNotFoundException or InvalidOperationException or FormatException or OverflowException)
    {
        Console.Error.WriteLine($"output_set=invalid-or-incomplete; verification refused: {ex.Message}");
        return 2;
    }
}

static void VerifyOutputRecord(JsonElement record, string selectedPath, string manifestDirectory, int rows)
{
    if (record.GetProperty("file").GetString() != Path.GetFileName(selectedPath) ||
        record.GetProperty("relative_path").GetString() != Relative(manifestDirectory, selectedPath) ||
        record.GetProperty("rows").GetInt32() != rows)
        throw new ArgumentException("Selected output does not match the manifest's locator or row count.");
    var sha = record.GetProperty("sha256").GetString();
    var length = record.GetProperty("bytes").GetInt64();
    if (sha is null || !Regex.IsMatch(sha, "^[0-9a-f]{64}$") || length < 0)
        throw new ArgumentException("Manifest output identity is invalid.");
    ValidatePublishedOutput(selectedPath, new OutputIdentity(sha, length));
}

static void RejectReparsePath(string path)
{
    for (string? current = Path.GetFullPath(path); current is not null; current = Path.GetDirectoryName(current))
    {
        try
        {
            if ((File.GetAttributes(current) & FileAttributes.ReparsePoint) != 0)
                throw new IOException("A source or output path contains a reparse point.");
        }
        catch (FileNotFoundException) { }
        catch (DirectoryNotFoundException) { }
    }
}

static void ValidateOutput(string root, string path)
{
    RejectReparsePath(path);
    var relative = Path.GetRelativePath(root, path);
    if (!Path.IsPathRooted(relative) && relative != ".." &&
        !relative.StartsWith(".." + Path.DirectorySeparatorChar, StringComparison.Ordinal))
        throw new IOException("Output must be outside the input tree.");
    if (File.Exists(path) || Directory.Exists(path))
        throw new IOException("Output already exists; select a fresh output directory.");
}

static IEnumerable<string> EnumerateDlls(string root, ISet<string> excluded)
{
    var pending = new Stack<string>();
    pending.Push(root);
    while (pending.Count != 0)
    {
        var directory = pending.Pop();
        RejectReparsePath(directory);
        foreach (var entry in Directory.EnumerateFileSystemEntries(directory))
        {
            var attributes = File.GetAttributes(entry);
            if ((attributes & FileAttributes.ReparsePoint) != 0)
                throw new IOException("Input enumeration encountered a reparse point.");
            if ((attributes & FileAttributes.Directory) != 0)
            {
                if (!excluded.Contains(Path.GetFileName(entry))) pending.Push(entry);
            }
            else if (Path.GetExtension(entry).Equals(".dll", StringComparison.OrdinalIgnoreCase))
                yield return Path.GetFullPath(entry);
        }
    }
}

static string NormalizeObservedAt(string? value)
{
    if (string.IsNullOrWhiteSpace(value))
        return "";
    if (!DateTimeOffset.TryParse(value, CultureInfo.InvariantCulture, DateTimeStyles.AssumeUniversal, out var parsed))
        throw new ArgumentException($"Invalid --observed-at value: {value}");
    return parsed.ToUniversalTime().ToString("O", CultureInfo.InvariantCulture);
}

static void ScanDll(
    byte[] snapshot,
    string assemblyName,
    string artifactSha256,
    List<RawRow> rows,
    List<Diagnostic> diagnostics)
{
    try
    {
        using var stream = new MemoryStream(snapshot, writable: false);
        using var assembly = AssemblyDefinition.ReadAssembly(stream);
        foreach (var type in AllTypes(assembly.MainModule.Types))
        {
            rows.AddRange(SignatureAttributes(assemblyName, artifactSha256, type.FullName, "", "", type.CustomAttributes));

            foreach (var field in type.Fields)
                rows.AddRange(SignatureAttributes(assemblyName, artifactSha256, type.FullName, field.Name, "", field.CustomAttributes));

            foreach (var method in type.Methods)
            {
                rows.AddRange(SignatureAttributes(assemblyName, artifactSha256, type.FullName, "", MethodIdentity(method), method.CustomAttributes));
                if (method.HasBody)
                    rows.AddRange(IlStrings(assemblyName, artifactSha256, type.FullName, method));
            }
        }
    }
    catch (Exception ex)
    {
        diagnostics.Add(new Diagnostic(
            artifactSha256,
            assemblyName,
            "assembly-metadata-scan",
            ex.GetType().Name,
            OneLine(ex.GetBaseException().Message)));
    }

    try
    {
        rows.AddRange(DllStrings(assemblyName, artifactSha256, snapshot));
    }
    catch (Exception ex)
    {
        diagnostics.Add(new Diagnostic(
            artifactSha256,
            assemblyName,
            "binary-string-scan",
            ex.GetType().Name,
            OneLine(ex.GetBaseException().Message)));
    }
}

static IEnumerable<RawRow> SignatureAttributes(
    string assembly,
    string artifactSha256,
    string type,
    string member,
    string method,
    IEnumerable<CustomAttribute> attrs)
{
    foreach (var attr in attrs)
    {
        if (!attr.AttributeType.Name.Contains("Signature", StringComparison.OrdinalIgnoreCase))
            continue;

        var value = attr.ConstructorArguments
            .Select(arg => ExtractAob(arg.Value?.ToString()))
            .FirstOrDefault(candidate => candidate is not null);
        if (value is null)
            continue;

        var locator = Locator(assembly, type, member, method, "attribute");
        yield return new RawRow(
            artifactSha256,
            assembly,
            type,
            member,
            method,
            "",
            value,
            "aob",
            "signature-attribute",
            "dll-static",
            "high",
            "static-only",
            locator,
            attr.AttributeType.FullName);
    }
}

static IEnumerable<RawRow> IlStrings(
    string assembly,
    string artifactSha256,
    string type,
    MethodDefinition method)
{
    var instructions = method.Body.Instructions;
    for (var index = 0; index < instructions.Count; index++)
    {
        if (instructions[index].OpCode.Code != Code.Ldstr || instructions[index].Operand is not string text)
            continue;
        var value = ExtractAob(text);
        if (value is null)
            continue;

        var sink = FindSink(instructions, index);
        var ilOffset = $"IL_{instructions[index].Offset:X4}";
        yield return new RawRow(
            artifactSha256,
            assembly,
            type,
            sink.Member,
            MethodIdentity(method),
            ilOffset,
            value,
            "aob",
            sink.DiscoveryMethod,
            "dll-static",
            sink.Confidence,
            "static-only",
            Locator(assembly, type, sink.Member, MethodIdentity(method), ilOffset),
            sink.Detail);
    }
}

static Sink FindSink(Mono.Collections.Generic.Collection<Instruction> instructions, int ldstrIndex)
{
    for (var index = ldstrIndex + 1; index <= Math.Min(instructions.Count - 1, ldstrIndex + SinkWindow); index++)
    {
        if (instructions[index].Operand is not MethodReference method)
            continue;

        var declaring = method.DeclaringType.FullName;
        var name = method.Name;
        if (instructions[index].OpCode.Code == Code.Newobj && declaring.Contains("CompSig", StringComparison.OrdinalIgnoreCase))
            return new Sink("", "il-ldstr-comp-sig", "medium", method.FullName);
        if (instructions[index].OpCode.Code == Code.Newobj && declaring.Contains("MemoryPatch", StringComparison.OrdinalIgnoreCase))
            return new Sink("", "il-ldstr-memory-patch", "medium", method.FullName);
        if (name.Contains("ScanText", StringComparison.OrdinalIgnoreCase) ||
            name.Contains("TryScanText", StringComparison.OrdinalIgnoreCase) ||
            name.Contains("ScanModule", StringComparison.OrdinalIgnoreCase))
            return new Sink(name, "il-ldstr-sigscanner", "medium", method.FullName);
        if (name.Contains("HookFromSignature", StringComparison.OrdinalIgnoreCase) ||
            name.Contains("GetHook", StringComparison.OrdinalIgnoreCase) ||
            name.Contains("GetDelegate", StringComparison.OrdinalIgnoreCase))
            return new Sink(name, "il-ldstr-hook-or-delegate", "medium", method.FullName);
    }

    return new Sink("", "il-ldstr-aob", "low", $"literal AoB with no classified sink within {SinkWindow} IL instructions");
}

static IEnumerable<RawRow> DllStrings(string assembly, string artifactSha256, byte[] bytes)
{
    foreach (var row in EncodedStrings(assembly, artifactSha256, bytes, Encoding.Latin1, "ascii-compatible", 1, 0))
        yield return row;
    foreach (var row in EncodedStrings(assembly, artifactSha256, bytes, Encoding.Unicode, "utf16le-even", 2, 0))
        yield return row;
    if (bytes.Length > 1)
    {
        foreach (var row in EncodedStrings(assembly, artifactSha256, bytes[1..], Encoding.Unicode, "utf16le-odd", 2, 1))
            yield return row;
    }
}

static IEnumerable<RawRow> EncodedStrings(
    string assembly,
    string artifactSha256,
    byte[] bytes,
    Encoding encoding,
    string label,
    int stride,
    int baseOffset)
{
    var seen = new HashSet<string>(StringComparer.Ordinal);
    var text = encoding.GetString(bytes);
    foreach (Match match in AobRegex().Matches(text))
    {
        var value = Normalize(match.Value);
        var byteOffset = baseOffset + match.Index * stride;
        var locator = $"{assembly}@0x{byteOffset:X}";
        var identity = $"{byteOffset}\u001f{value}";
        if (!seen.Add(identity))
            continue;

        yield return new RawRow(
            artifactSha256,
            assembly,
            "",
            "",
            "",
            $"0x{byteOffset:X}",
            value,
            "aob",
            "dll-string-inventory",
            "dll-static",
            "low",
            "static-only",
            locator,
            label);
    }
}

static IEnumerable<TypeDefinition> AllTypes(IEnumerable<TypeDefinition> types)
{
    foreach (var type in types)
    {
        yield return type;
        foreach (var nested in AllTypes(type.NestedTypes))
            yield return nested;
    }
}

static bool HasExcludedDirectory(string root, string path, ISet<string> excluded)
{
    var relative = Path.GetRelativePath(root, path);
    var directory = Path.GetDirectoryName(relative);
    if (string.IsNullOrWhiteSpace(directory))
        return false;
    return directory
        .Split(
            new[] { Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar },
            StringSplitOptions.RemoveEmptyEntries)
        .Any(excluded.Contains);
}

static EvidenceRow ToEvidenceRow(string captureId, RawRow row)
{
    var seed = string.Join(
        "\u001f",
        new[]
        {
            SchemaVersion,
            captureId,
            row.ArtifactSha256,
            row.Assembly,
            row.TypeName,
            row.Member,
            row.Method,
            row.IlOffset,
            row.Value,
            row.ValueKind,
            row.DiscoveryMethod,
            row.EvidenceKind,
            row.Confidence,
            row.ValidationScope,
            row.SourceLocator,
            row.Detail,
        });
    return new EvidenceRow(EvidenceId(seed), row);
}

static string ComputeCaptureId(string packageKey, IReadOnlyList<Artifact> artifacts)
{
    var builder = new StringBuilder();
    builder.Append(SchemaVersion).Append('\n');
    builder.Append(ScannerVersion).Append('\n');
    builder.Append(packageKey).Append('\n');
    foreach (var artifact in artifacts)
        builder.Append(artifact.Assembly).Append('\u001f').Append(artifact.Sha256).Append('\u001f').Append(artifact.Size).Append('\n');
    return EvidenceId(builder.ToString());
}

static string EvidenceId(string seed)
{
    var bytes = SHA256.HashData(Encoding.UTF8.GetBytes(seed));
    return Convert.ToHexString(bytes).ToLowerInvariant();
}

static string Sha256File(string path)
{
    using var stream = File.OpenRead(path);
    return Convert.ToHexString(SHA256.HashData(stream)).ToLowerInvariant();
}

static OutputIdentity WriteEvidenceCsv(string path, string captureId, string packageKey, IReadOnlyList<EvidenceRow> rows)
{
    return WriteAtomically(path, stream =>
    {
        using var writer = new StreamWriter(stream, new UTF8Encoding(true), 4096, leaveOpen: true);
        writer.WriteLine("schema_version,evidence_id,capture_id,package_key,artifact_sha256,assembly,type_name,member,method,il_offset,value,value_kind,discovery_method,evidence_kind,confidence,validation_scope,source_locator,detail");
        foreach (var item in rows)
        {
            var row = item.Row;
            writer.WriteLine(string.Join(
                ",",
                Csv(SchemaVersion),
                Csv(item.EvidenceId),
                Csv(captureId),
                Csv(packageKey),
                Csv(row.ArtifactSha256),
                Csv(row.Assembly),
                Csv(row.TypeName),
                Csv(row.Member),
                Csv(row.Method),
                Csv(row.IlOffset),
                Csv(row.Value),
                Csv(row.ValueKind),
                Csv(row.DiscoveryMethod),
                Csv(row.EvidenceKind),
                Csv(row.Confidence),
                Csv(row.ValidationScope),
                Csv(row.SourceLocator),
                Csv(row.Detail)));
        }
        writer.Flush();
    });
}

static OutputIdentity WriteDiagnosticsCsv(string path, string captureId, string packageKey, IReadOnlyList<Diagnostic> rows)
{
    return WriteAtomically(path, stream =>
    {
        using var writer = new StreamWriter(stream, new UTF8Encoding(true), 4096, leaveOpen: true);
        writer.WriteLine("schema_version,capture_id,package_key,artifact_sha256,assembly,stage,error_type,message");
        foreach (var row in rows)
        {
            writer.WriteLine(string.Join(
                ",",
                Csv(SchemaVersion),
                Csv(captureId),
                Csv(packageKey),
                Csv(row.ArtifactSha256),
                Csv(row.Assembly),
                Csv(row.Stage),
                Csv(row.ErrorType),
                Csv(row.Message)));
        }
        writer.Flush();
    });
}

static void WriteJson<T>(string path, T value)
{
    var json = JsonSerializer.Serialize(value, new JsonSerializerOptions { WriteIndented = true }) + "\n";
    WriteAtomically(path, stream =>
    {
        using var writer = new StreamWriter(stream, new UTF8Encoding(false), 4096, leaveOpen: true);
        writer.Write(json);
        writer.Flush();
    });
}

static OutputIdentity WriteAtomically(string path, Action<Stream> write)
{
    var fullPath = Path.GetFullPath(path);
    RejectReparsePath(fullPath);
    var directory = Path.GetDirectoryName(fullPath)!;
    Directory.CreateDirectory(directory);
    var temporary = Path.Combine(directory, $".{Path.GetFileName(fullPath)}.{Guid.NewGuid():N}.tmp");
    try
    {
        using (var stream = new FileStream(temporary, FileMode.CreateNew, FileAccess.Write, FileShare.None))
        {
            write(stream);
            stream.Flush(flushToDisk: true);
        }
        var identity = new OutputIdentity(Sha256File(temporary), new FileInfo(temporary).Length);
        RejectReparsePath(fullPath);
        File.Move(temporary, fullPath, overwrite: false);
        return identity;
    }
    finally
    {
        if (File.Exists(temporary))
            File.Delete(temporary);
    }
}

static string? ExtractAob(string? value)
{
    if (string.IsNullOrWhiteSpace(value))
        return null;
    var match = AobRegex().Match(value);
    return match.Success ? Normalize(match.Value) : null;
}

static string Normalize(string value) => Regex.Replace(value.Trim(), @"\s+", " ").ToUpperInvariant();
static string Csv(string value) => "\"" + (value ?? "").Replace("\"", "\"\"") + "\"";
static string Relative(string root, string path) => Path.GetRelativePath(root, path).Replace('\\', '/');
static string OneLine(string value) => Regex.Replace(value ?? "", @"\s+", " ").Trim();
static string MethodIdentity(MethodDefinition method) => $"{method.FullName} [token=0x{method.MetadataToken.ToUInt32():X8};mvid={method.Module.Mvid:D}]";

static string Locator(string assembly, string type, string member, string method, string position)
{
    var symbol = !string.IsNullOrWhiteSpace(method) ? method + (string.IsNullOrWhiteSpace(member) ? "" : "::sink=" + member) : member;
    return $"{assembly}#{type}{(string.IsNullOrWhiteSpace(symbol) ? "" : "::" + symbol)}@{position}";
}

partial class Program
{
    [GeneratedRegex(@"(?<![0-9A-Fa-f?])(?:[0-9A-Fa-f?]{2}\s+){4,}[0-9A-Fa-f?]{2}(?![0-9A-Fa-f?])")]
    private static partial Regex AobRegex();

    [GeneratedRegex(@"^(?:[0-9A-F?]{2}\s+){4,}[0-9A-F?]{2}$", RegexOptions.IgnoreCase)]
    private static partial Regex FullAobRegex();
}

sealed record Options(
    string? Root,
    string? Output,
    string? ErrorsOutput,
    string? ManifestOutput,
    string? PackageKey,
    string? ObservedAt,
    string? VerifyManifest,
    bool Help);

sealed record OutputIdentity(string Sha256, long Size);

sealed record Artifact(string Assembly, string Sha256, long Size);

sealed record RawRow(
    string ArtifactSha256,
    string Assembly,
    string TypeName,
    string Member,
    string Method,
    string IlOffset,
    string Value,
    string ValueKind,
    string DiscoveryMethod,
    string EvidenceKind,
    string Confidence,
    string ValidationScope,
    string SourceLocator,
    string Detail);

sealed record EvidenceRow(string EvidenceId, RawRow Row);
sealed record Diagnostic(string ArtifactSha256, string Assembly, string Stage, string ErrorType, string Message);
sealed record Sink(string Member, string DiscoveryMethod, string Confidence, string Detail);
'''


def validate_project_name(value: str) -> str:
    if not PROJECT_NAME_RE.fullmatch(value):
        raise argparse.ArgumentTypeError(
            "project name must start with a letter or underscore and contain only letters, digits, '.', '_', or '-'"
        )
    return value


def validate_framework(value: str) -> str:
    if not FRAMEWORK_RE.fullmatch(value):
        raise argparse.ArgumentTypeError("framework must look like net8.0 or net10.0")
    return value


def parse_sdk_versions(output: str) -> list[tuple[int, int, str]]:
    versions: list[tuple[int, int, str]] = []
    for line in output.splitlines():
        match = SDK_LINE_RE.match(line)
        if match:
            versions.append((int(match.group("major")), int(match.group("minor")), line.strip()))
    return versions


def check_dotnet_sdk(dotnet: str, framework: str, capture_directory: Path | None = None) -> list[str]:
    required = FRAMEWORK_RE.fullmatch(framework)
    if required is None:
        raise RuntimeError(f"Unsupported target framework: {framework}")
    required_version = (int(required.group("major")), int(required.group("minor")))

    if capture_directory is None:
        capture_directory = Path(tempfile.mkdtemp(prefix="xa-sdk-preflight-"))
    else:
        reject_reparse_path(capture_directory)
        capture_directory.mkdir(parents=True, exist_ok=False)
    result = invocation.capture_command([dotnet, "--list-sdks"], capture_directory, capture_directory, "sdk", 20)
    if result["status"] != "succeeded":
        raise RuntimeError(f"dotnet --list-sdks {result['status']}; private receipt: {capture_directory / result['receipt']}")
    installed = parse_sdk_versions((capture_directory / result["stdout"]).read_text(encoding="utf-8-sig", errors="replace"))
    compatible = [line for major, minor, line in installed if (major, minor) >= required_version]
    if not installed:
        raise RuntimeError(
            f"no .NET SDK is installed; {framework} requires SDK {required_version[0]}.{required_version[1]} or newer"
        )
    if not compatible:
        found = ", ".join(line for _, _, line in installed)
        raise RuntimeError(f"no SDK can target {framework}; installed SDKs: {found}")
    return compatible


def reject_reparse_path(path: Path) -> None:
    for candidate in (path.absolute(), *path.absolute().parents):
        try:
            info = candidate.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400):
            raise OSError("Generated output cannot traverse a symbolic link or reparse point")


def atomic_write_text(path: Path, text: str) -> None:
    reject_reparse_path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="\n",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as handle:
            temporary = Path(handle.name)
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
        temporary = None
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Scaffold a deterministic Mono.Cecil signature probe.")
    parser.add_argument("--out", required=True, type=Path, help="Output directory for the probe project.")
    parser.add_argument("--name", default="SigProbe", type=validate_project_name, help="Project name.")
    parser.add_argument(
        "--framework",
        default=DEFAULT_FRAMEWORK,
        type=validate_framework,
        help=f"Target framework (default: {DEFAULT_FRAMEWORK}).",
    )
    parser.add_argument("--dotnet", default="dotnet", help="dotnet executable used for SDK preflight.")
    parser.add_argument(
        "--skip-dotnet-check",
        action="store_true",
        help="Generate source without checking the local SDK; use only when another environment will build it.",
    )
    parser.add_argument("--force", action="store_true", help="Atomically replace existing generated files.")
    parser.add_argument("--with-flow", action="store_true", help="Include optional pinned Echo/dnlib static producer analysis; requires the documented upstream package feed when built.")
    parser.add_argument("--version", action="version", version=f"%(prog)s {SCAFFOLDER_VERSION}")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        reject_reparse_path(args.out)
    except OSError as exc:
        print(f"Output preflight failed: {exc}", file=sys.stderr)
        return 2
    out = args.out.resolve()
    project_path = out / f"{args.name}.csproj"
    program_path = out / "Program.cs"
    asset_root = Path(__file__).resolve().parents[1] / "assets"
    asset_names = ("ManagedDependencies.cs", "ManagedFlow.cs")
    try:
        assets = {name: (asset_root / name).read_text(encoding="utf-8") for name in asset_names}
    except OSError as exc:
        print(f"Generated source asset unavailable: {exc}", file=sys.stderr)
        return 2
    targets = (project_path, program_path, *(out / name for name in asset_names), out / "NuGet.Config", out / "generation.json")
    conflicts = [path for path in targets if path.exists()]
    if conflicts and not args.force:
        print(
            "Refusing to overwrite existing generated files without --force: "
            + ", ".join(str(path) for path in conflicts),
            file=sys.stderr,
        )
        return 2

    sdk_capture = None
    if not args.skip_dotnet_check:
        sdk_capture = out.parent / (out.name + ".sdk-" + uuid.uuid4().hex)
        try:
            compatible = check_dotnet_sdk(args.dotnet, args.framework, sdk_capture)
        except RuntimeError as exc:
            print(f"SDK preflight failed: {exc}", file=sys.stderr)
            return 2
        print(f"SDK preflight passed for {args.framework}: {compatible[0]}")

    project = PROJECT_TEMPLATE.replace("__TARGET_FRAMEWORK__", args.framework)
    if args.with_flow:
        project = project.replace("</PropertyGroup>", "  <DefineConstants>$(DefineConstants);MANAGED_FLOW</DefineConstants>\n    <RestorePackagesWithLockFile>true</RestorePackagesWithLockFile>\n  </PropertyGroup>", 1)
        packages = "\n".join(f'    <PackageReference Include="{name}" Version="[1.0.0-master.378]" />' for name in ("Echo", "Echo.ControlFlow", "Echo.DataFlow", "Echo.Platforms.Dnlib"))
        project = project.replace("</ItemGroup>", packages + '\n    <PackageReference Include="dnlib" Version="[4.5.0]" />\n  </ItemGroup>', 1)
    sources = '<add key="nuget.org" value="https://api.nuget.org/v3/index.json" />'
    mapping = '<packageSource key="nuget.org"><package pattern="*" /></packageSource>'
    if args.with_flow:
        sources += '<add key="Echo" value="https://nuget.washi.dev/v3/index.json" />'
        mapping += '<packageSource key="Echo"><package pattern="Echo" /><package pattern="Echo.*" /></packageSource>'
    config = '<?xml version="1.0" encoding="utf-8"?>\n<configuration>\n  <packageSources><clear />' + sources + '</packageSources>\n  <packageSourceMapping>' + mapping + '</packageSourceMapping>\n</configuration>\n'
    generated = {project_path.name: project, program_path.name: PROGRAM_TEMPLATE, **assets, "NuGet.Config": config}
    receipt = {
        "schema": "xa-managed-probe-generation-v1",
        "generator_version": SCAFFOLDER_VERSION,
        "generator_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "project_name": args.name,
        "target_framework": args.framework,
        "with_flow": args.with_flow,
        "sdk_preflight": invocation.file_identity(sdk_capture / "sdk.invocation.json.bin") if sdk_capture else None,
        "generated_files": {name: {"sha256": hashlib.sha256(content.encode("utf-8")).hexdigest(), "bytes": len(content.encode("utf-8"))} for name, content in sorted(generated.items())},
        "boundary": "Source generation identities only; build, dependency resolution and tool execution require their own receipts.",
    }
    for name, content in generated.items():
        atomic_write_text(out / name, content)
        print(f"Created {out / name}")
    atomic_write_text(out / "generation.json", json.dumps(receipt, indent=2) + "\n")
    print(f"Created {out / 'generation.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
