// Fixed, analyst-authored static export. It never calls an input entry point.
// Ghidra API references: Ghidra 12.2, Apache-2.0 project; no upstream implementation copied.
// @category XA.Static

import com.google.gson.Gson;
import com.google.gson.GsonBuilder;
import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import ghidra.app.decompiler.DecompInterface;
import ghidra.app.decompiler.DecompileResults;
import ghidra.app.util.headless.HeadlessScript;
import ghidra.framework.Application;
import ghidra.program.model.address.Address;
import ghidra.program.model.listing.Data;
import ghidra.program.model.listing.DataIterator;
import ghidra.program.model.listing.Function;
import ghidra.program.model.listing.FunctionIterator;
import ghidra.program.model.listing.Instruction;
import ghidra.program.model.listing.InstructionIterator;
import ghidra.program.model.mem.MemoryBlock;
import ghidra.program.model.symbol.Reference;
import ghidra.program.model.symbol.ReferenceIterator;
import ghidra.program.model.symbol.Symbol;
import java.io.BufferedWriter;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardOpenOption;
import java.util.ArrayList;
import java.util.HexFormat;
import java.util.List;
import java.util.Map;

public class XANativeExport extends HeadlessScript {
    private final Gson json = new GsonBuilder().disableHtmlEscaping().create();

    private void line(BufferedWriter writer, JsonObject row) throws Exception {
        writer.write(json.toJson(row));
        writer.newLine();
        writer.flush();
    }

    private JsonObject reference(Reference ref) {
        JsonObject row = new JsonObject();
        row.addProperty("from_address", ref.getFromAddress().toString());
        row.addProperty("to_address", ref.getToAddress().toString());
        row.addProperty("type", ref.getReferenceType().toString());
        row.addProperty("operand_index", ref.getOperandIndex());
        row.addProperty("external", ref.isExternalReference());
        row.addProperty("source", ref.getSource().toString());
        Symbol symbol = currentProgram.getSymbolTable().getPrimarySymbol(ref.getToAddress());
        if (symbol != null) row.addProperty("to_symbol", symbol.getName(true));
        Function target = currentProgram.getFunctionManager().getFunctionAt(ref.getToAddress());
        if (target != null) row.addProperty("to_function_entry", target.getEntryPoint().toString());
        return row;
    }

    private JsonObject describe(Function function, DecompInterface decompiler, int timeout) throws Exception {
        JsonObject row = new JsonObject();
        row.addProperty("record_type", "function");
        row.addProperty("entry", function.getEntryPoint().toString());
        row.addProperty("name", function.getName(true));
        row.addProperty("prototype", function.getPrototypeString(true, true));
        row.addProperty("body_min", function.getBody().getMinAddress().toString());
        row.addProperty("body_max", function.getBody().getMaxAddress().toString());
        row.addProperty("body_address_count", function.getBody().getNumAddresses());
        row.addProperty("thunk", function.isThunk());
        row.addProperty("external", function.isExternal());
        row.addProperty("diagnostic", "");
        JsonArray warnings = new JsonArray();
        row.add("pseudocode_warnings", warnings);
        JsonArray instructions = new JsonArray();
        int computedFlows = 0;
        InstructionIterator iterator = currentProgram.getListing().getInstructions(function.getBody(), true);
        while (iterator.hasNext()) {
            Instruction instruction = iterator.next();
            JsonObject item = new JsonObject();
            item.addProperty("address", instruction.getAddress().toString());
            item.addProperty("length", instruction.getLength());
            item.addProperty("bytes", HexFormat.of().formatHex(instruction.getBytes()));
            item.addProperty("text", instruction.toString());
            item.addProperty("flow_type", instruction.getFlowType().toString());
            if (instruction.getFlowType().isComputed()) computedFlows++;
            JsonArray refs = new JsonArray();
            for (Reference ref : currentProgram.getReferenceManager().getReferencesFrom(instruction.getAddress())) refs.add(reference(ref));
            item.add("references", refs);
            instructions.add(item);
        }
        row.add("instructions", instructions);
        row.addProperty("computed_flow_instructions", computedFlows);
        JsonArray incoming = new JsonArray();
        ReferenceIterator callers = currentProgram.getReferenceManager().getReferencesTo(function.getEntryPoint());
        while (callers.hasNext()) incoming.add(reference(callers.next()));
        row.add("entry_references", incoming);
        if (function.isExternal()) {
            row.addProperty("decompilation_status", "external_no_body");
        } else {
            DecompileResults result = decompiler.decompileFunction(function, timeout, monitor);
            row.addProperty("decompilation_status", result.decompileCompleted() ? "completed" : result.isTimedOut() ? "timed_out" : "failed");
            row.addProperty("diagnostic", result.getErrorMessage() == null ? "" : result.getErrorMessage());
            if (result.decompileCompleted() && result.getDecompiledFunction() != null) {
                String c = result.getDecompiledFunction().getC();
                row.addProperty("c", c);
                c.lines().filter(text -> text.stripLeading().startsWith("/* WARNING:")).forEach(warnings::add);
                row.addProperty("signature", result.getDecompiledFunction().getSignature());
            }
        }
        return row;
    }

    @Override
    public void run() throws Exception {
        String[] args = getScriptArgs();
        if (currentProgram == null || args.length < 2) throw new IllegalArgumentException("Expected a program, mode and exclusive output path");
        Path output = Path.of(args[1]);
        if (args[0].equals("prepare")) {
            Map<String, String> options = getCurrentAnalysisOptionsAndValues(currentProgram);
            JsonArray disabled = new JsonArray();
            // No external PDB lookup is requested by this deterministic static route.
            for (String name : List.of("PDB Universal", "PDB")) {
                if (options.containsKey(name)) {
                    setAnalysisOption(currentProgram, name, "false");
                    disabled.add(name);
                }
            }
            JsonObject row = new JsonObject();
            row.addProperty("record_type", "analysis_options");
            row.addProperty("schema_version", 1);
            row.add("disabled_analyzers", disabled);
            row.add("effective_options", json.toJsonTree(getCurrentAnalysisOptionsAndValues(currentProgram)));
            try (BufferedWriter writer = Files.newBufferedWriter(output, StandardCharsets.UTF_8, StandardOpenOption.CREATE_NEW, StandardOpenOption.WRITE)) { line(writer, row); }
            return;
        }
        if (!args[0].equals("export") || args.length != 4) throw new IllegalArgumentException("Expected export, output, selector and timeout");
        String selector = args[2];
        int timeout = Integer.parseInt(args[3]);
        if (timeout < 1 || timeout > 600) throw new IllegalArgumentException("Invalid per-function timeout");
        List<Function> all = new ArrayList<>();
        FunctionIterator functions = currentProgram.getFunctionManager().getFunctions(true);
        while (functions.hasNext()) all.add(functions.next());
        List<Function> selected = new ArrayList<>();
        Address requested = selector.startsWith("address:") ? currentProgram.getAddressFactory().getAddress(selector.substring(8)) : null;
        for (Function function : all) {
            if (selector.equals("all") || (selector.startsWith("name:") && function.getName(true).equals(selector.substring(5))) || (requested != null && function.getEntryPoint().equals(requested))) selected.add(function);
        }
        boolean ambiguous = !selector.equals("all") && selected.size() > 1;
        if (ambiguous) selected.clear();
        try (BufferedWriter writer = Files.newBufferedWriter(output, StandardCharsets.UTF_8, StandardOpenOption.CREATE_NEW, StandardOpenOption.WRITE)) {
            JsonObject program = new JsonObject();
            program.addProperty("record_type", "program");
            program.addProperty("schema_version", 1);
            program.addProperty("engine_version", Application.getApplicationVersion());
            program.addProperty("name", currentProgram.getName());
            program.addProperty("executable_sha256", currentProgram.getExecutableSHA256());
            program.addProperty("executable_format", currentProgram.getExecutableFormat());
            program.addProperty("language_id", currentProgram.getLanguageID().toString());
            program.addProperty("compiler_spec_id", currentProgram.getCompilerSpec().getCompilerSpecID().toString());
            program.addProperty("image_base", currentProgram.getImageBase().toString());
            program.addProperty("address_bits", currentProgram.getAddressFactory().getDefaultAddressSpace().getSize());
            program.addProperty("big_endian", currentProgram.getLanguage().isBigEndian());
            program.addProperty("selector", selector);
            program.addProperty("functions_discovered", all.size());
            program.addProperty("functions_selected", selected.size());
            program.addProperty("selection_ambiguous", ambiguous);
            program.addProperty("analysis_timed_out", analysisTimeoutOccurred());
            JsonArray libraries = new JsonArray();
            String[] externalLibraries = currentProgram.getExternalManager().getExternalLibraryNames();
            java.util.Arrays.sort(externalLibraries);
            for (String library : externalLibraries) libraries.add(library);
            program.add("external_libraries", libraries);
            program.addProperty("library_body_analysis_requested", false);
            JsonArray blocks = new JsonArray();
            for (MemoryBlock block : currentProgram.getMemory().getBlocks()) {
                JsonObject row = new JsonObject();
                row.addProperty("name", block.getName()); row.addProperty("start", block.getStart().toString()); row.addProperty("end", block.getEnd().toString());
                row.addProperty("size", block.getSize()); row.addProperty("read", block.isRead()); row.addProperty("write", block.isWrite()); row.addProperty("execute", block.isExecute()); row.addProperty("initialized", block.isInitialized());
                blocks.add(row);
            }
            program.add("memory_blocks", blocks);
            line(writer, program);
            DecompInterface decompiler = new DecompInterface();
            int completed = 0, failed = 0, emitted = 0, computed = 0, warningFunctions = 0, diagnosticFunctions = 0;
            try {
                if (!decompiler.openProgram(currentProgram)) throw new IllegalStateException("Decompiler could not open the imported program: " + decompiler.getLastMessage());
                for (Function function : selected) {
                    if (monitor.isCancelled()) break;
                    JsonObject row;
                    try { row = describe(function, decompiler, timeout); }
                    catch (Exception error) {
                        row = new JsonObject(); row.addProperty("record_type", "function"); row.addProperty("entry", function.getEntryPoint().toString()); row.addProperty("name", function.getName(true));
                        row.addProperty("decompilation_status", "failed"); row.addProperty("diagnostic", error.getClass().getName() + ": " + error.getMessage());
                        row.add("pseudocode_warnings", new JsonArray());
                    }
                    if (row.get("decompilation_status").getAsString().equals("completed")) completed++; else failed++;
                    if (row.getAsJsonArray("pseudocode_warnings").size() > 0) warningFunctions++;
                    if (!row.get("diagnostic").getAsString().isEmpty()) diagnosticFunctions++;
                    if (row.has("computed_flow_instructions")) computed += row.get("computed_flow_instructions").getAsInt();
                    line(writer, row); emitted++;
                }
            } finally { decompiler.dispose(); }
            int dataCount = 0;
            DataIterator data = currentProgram.getListing().getDefinedData(true);
            while (data.hasNext() && !monitor.isCancelled()) {
                Data item = data.next();
                JsonObject row = new JsonObject(); row.addProperty("record_type", "defined_data"); row.addProperty("address", item.getAddress().toString());
                row.addProperty("length", item.getLength()); row.addProperty("type", item.getDataType().getPathName()); row.addProperty("representation", item.getDefaultValueRepresentation());
                line(writer, row); dataCount++;
            }
            JsonObject coverage = new JsonObject();
            coverage.addProperty("record_type", "coverage"); coverage.addProperty("export_complete", !monitor.isCancelled() && emitted == selected.size());
            coverage.addProperty("functions_discovered", all.size()); coverage.addProperty("functions_selected", selected.size()); coverage.addProperty("function_records", emitted);
            coverage.addProperty("decompiled", completed); coverage.addProperty("failed_or_external", failed); coverage.addProperty("defined_data_records", dataCount);
            coverage.addProperty("defined_data_scope", "whole_imported_program_engine_defined_data");
            coverage.addProperty("pseudocode_warning_functions", warningFunctions); coverage.addProperty("diagnostic_functions", diagnosticFunctions);
            coverage.addProperty("computed_flow_instructions", computed); coverage.addProperty("selection_ambiguous", ambiguous); coverage.addProperty("analysis_timed_out", analysisTimeoutOccurred());
            coverage.addProperty("semantic_complete", false);
            coverage.addProperty("boundary", "Engine-discovered functions and references only; pseudocode, function boundaries and indirect targets require analyst verification. No target execution occurred.");
            line(writer, coverage);
        }
    }
}
