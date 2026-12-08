# Document-guided dataframe agent

## Goal

A user uploads a methods document and a CSV, then asks the agent to apply the method or test an idea from the document. RAGFlow retrieves the methodology. A Python interpreter on NYU Bursting runs the generated analysis on the original CSV. The response includes the results, the code that ran, the supporting passages, and any assumptions or deviations.

The first version supports one CSV and one indexed, text-readable methods document per run. Ordinary bootstrap confidence intervals are the first test from the course proposal. A linear regression test exercises a different method through the same interpreter and tool interface.

## Architecture

| Component | Responsibility |
| --- | --- |
| RAGFlow Dataset | Parse, embed, and index the methods document. Keep the CSV as an analysis input. |
| RAGFlow Workflow | Use `Begin → Retrieval → Agent → Message`. The Agent uses the model configured in RAGFlow to choose tools, generate code, and interpret results. |
| Bursting Python bridge | Provide `list_csvs`, `inspect_csv`, and `run_python` as local subprocess tools. Run generated code in an isolated process on the active Bursting worker with one CSV and the worker's Python environment. |

The first version uses filenames from a dedicated directory on the worker. The subprocess interface passed all three tool checks inside the staged RAGFlow container. The workflow draft also completed a sales calculation and a PDF-guided bootstrap interval using the patched API on Bursting. [Verified tests](MEMORY.md)

## Use of general knowledge

- Keep the **Project Proposal** chat document-only so it remains a reliable retrieval test. Use a separate chat for general questions such as “How do I implement linear regression?”
- Let the **dataframe agent** use general knowledge to write Python and explain statistical concepts. Cite the uploaded methodology for every analysis choice attributed to it. If the source leaves a choice open, ask when it materially affects the analysis or label the default used when proceeding is reasonable.

## Agent run

1. **Retrieve the method.** The Retrieval node passes relevant passages to the Agent. A vague request such as “test an idea from the document” should produce a specific hypothesis tied to a passage.
2. **Inspect the CSV.** Use `list_csvs` to discover staged filenames and `inspect_csv(csv)` to get column names, inferred types, and row count. The model receives the schema and bounded tool outputs needed for the task.
3. **Specify the analysis.** Record the intended method or hypothesis, column mapping, preprocessing, parameters, assumptions, and expected outputs. Cite the passages behind source requirements and label any defaults. If a required variable is ambiguous, the sources conflict, or the data cannot support the procedure, return a focused clarification or an explanation before running code.
4. **Generate and execute Python.** `run_python(csv, code)` runs the script in a fresh sandbox with a read-only copy of the CSV, available as `df`. The bridge bounds runtime, memory, and output size. The Agent reads stdout, stderr, and the exit status before interpreting the result.
5. **Report results.** Return a short interpretation, the computed values, the executed code, citations, and any deviations from the method. Report execution failures separately from an analysis that completed and found no effect.

## Implementation sequence

1. **Verify the runner on Bursting.** Run a known script against a small synthetic CSV and compare its output with independently calculated values. Verify that the runner cannot access unrelated files or credentials and that timeouts stop execution.
2. **Connect the Agent tools.** Build and deploy the patched API, then verify that the workflow owner can invoke the tools in the selected draft and that the model reads their outputs.
3. **Verify the full workflow.** Run a document-guided question against a staged file, then compare the tool output and cited methodology with an independent reference.

## Acceptance checks

| Test | Expected evidence |
| --- | --- |
| Bootstrap from a document | The executed code follows the specified statistic, resampling unit, repetition count, and interval construction. Results agree with the reference within the declared tolerance. |
| Change the document, keep the CSV and question | Two methods documents specify different statistics, such as mean and median, on the same skewed CSV. The retrieved passage changes the plan, executed code, and reported result accordingly. |
| Regression through the same runner | A second document specifies the regression and its preprocessing. The same agent and runner execute it, and key results match an independent reference fit. |
| Missing or ambiguous method input | The agent asks a targeted question or explains what is missing before execution. |
| End-to-end workflow | A user submits a question naming a staged CSV in RAGFlow. The response includes a result from the original rows, the executed code, and a citation that supports the method. |

For the course benchmark, keep the model, agent, CSV, initial request, and execution limits the same in the two Groq conditions. Supply retrieved passages in one condition and omit them in the other. Compare method fidelity, numerical correctness, clarification behavior, execution success, and source support where applicable. Treat ChatGPT data analysis as the separate product comparison described in the proposal. [Planned evaluation](README.md#planned-evaluation)
