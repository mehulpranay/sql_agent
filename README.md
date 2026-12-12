# NL2SQL agent: giving a text-to-SQL model tools

A ReAct agent for Spider that looks at the database before and while it writes SQL. This is Part 2 of the NL2SQL series. Part 1 fine-tuned Llama 3.1 8B with QLoRA and reached 85.59% execution accuracy on the Spider dev set: [Part 1 write-up](https://www.kaggle.com/code/mehulkumar99/blog-question-to-sql-query-spider-1). Part 2 write-up (ten annotated runs): [Google Doc](https://docs.google.com/document/d/1AMv45QOjLP_pNrJvYFTXw5DdSenJ11ZhEOdjugVegX4/edit?usp=drivesdk&ouid=100398964835883099927).

Live demo: https://mehul-sql-agent.duckdns.org (a few demo databases, a daily question limit per visitor).

## Summary

- The agent answers 76.6% of the 1034 Spider dev questions on the dev database (792 questions). The fine-tuned model from Part 1 answers 84.7% under the same evaluator.
- The two systems fail on different questions. A perfect chooser between them would pass 92.6%.
- Of the 125 questions that only the fine-tuned model passes (in the 885 it passes under its own evaluator), about 4 in 10 are defects in the benchmark data or gold queries, 2 in 10 are ambiguous or ties, 3 in 10 are Spider conventions the fine-tuned model learned in training, and 1 in 10 are agent mistakes.
- A prompt change (v2a) that makes the agent return only the columns the question names lifts the agent to 80.4%. It is not in production: the extra columns the agent adds are useful to a person reading the answer, and Spider scores them as wrong. **The production agent keeps the original v1 prompt.**

## Architecture

### Agent core

![Agent core: one question becomes SQL through a loop of model choices and fixed tools](docs/architecture-agent-core.svg)

### Request flow

![Request flow: browser to Caddy to the container and back](docs/architecture-request-flow.svg)

## Results on the full dev set

Spider 1.0 dev, 1034 questions, one run per system.

| System | Dev db | Official: Variant dbs |
| --- | --- | --- |
| Agent v1 (production prompt) | 792 (76.6%) | 696 (67.3%) |
| Agent v2a (tested, not shipped) | 831 (80.4%) | 715 (69.1%) |
| Fine-tuned Llama 3.1 8B (Part 1) | 876 (84.7%) | 784 (75.8%) |

How the numbers are scored:

- **Dev db** compares the query's rows with the gold rows on the original Spider dev database. This is the headline measure, because a deployed agent works against one real database.
- **Official: Variant dbs** is the test-suite evaluator ([test-suite-sql-eval](https://github.com/taoyds/test-suite-sql-eval), `keep_distinct`). It also runs each query on about 50 altered copies of the data. It catches queries that pass by coincidence, and it fails queries that are right for the data the agent saw. It is a robustness check, not the target.
- The **85.59%** in the Part 1 write-up comes from a custom evaluator that checks the dev database only, sorts columns by name and uses a dev gold corrected in 28 rows. The same predictions score 84.7% on the dev db under the official comparison.

## Where the gap to the fine-tuned model comes from

On the dev db the fine-tuned model is ahead of agent v2a by 45 questions. I read the SQL of the 125 questions in the 885 that only the fine-tuned model passes and gave each one main cause. The queries were read, not executed, so the ties are unverified.

| Cause | Questions | Share |
| --- | --- | --- |
| Gold query issues (text columns compared as raw text, gold that does not match its question) | 17 | 14% |
| Ambiguity (several defensible answers or column choices) | 19 | 15% |
| Tie breaks | 5 | 4% |
| Literals (whitespace-padded values in `flight_2`) | 35 | 28% |
| Conventions the fine-tuned model learned (inner join against `LEFT JOIN`, `DISTINCT`, `COUNT(*)`, a helper column) | 35 | 28% |
| Agent errors | 14 | 11% |

The shares for conventions and agent errors move by about 5 to 6 points depending on where eight helper-column cases and six `wta_1` cases are counted.

**The `flight_2` literals.** The `flight_2` database stores padded text such as `'Aberdeen '` and `' APG'`. The gold queries use unpadded literals, so gold appears to return no rows, which was inferred from the queries and scores and not run directly. The agent finds the stored value with `search_value`, uses it and returns real rows, so it fails the comparison. The fine-tuned model never sees the data and matches gold. On the dev db the fine-tuned model passes 78 of the 80 `flight_2` questions and agent v2a passes 36, a difference of 42 against the overall gap of 45. Making the agent copy the literal from the question would raise the score by returning no rows on a padded database, so this is left as it is.

## Experiments, and what was decided

| Change | Tested on | Result | Decision |
| --- | --- | --- | --- |
| Two worked examples in the prompt | 149 questions the fine-tuned model fails, 3 runs each | Agent's built-in exact-match check: mean 70 without, 76 with | Kept |
| v2a: return only the columns the question names | Full set | Dev db 792 to 831, Official: Variant dbs 696 to 715 | **Not shipped**: most of the gain comes from returning fewer columns, and the extra columns are useful to a reader |
| v2b: column profile metadata (row counts, distinct values, null counts, primary-key flag) | 149, 3 runs each | No change in the score (dev db 81, 81, 82 against 82, 81, 81 for v2a); about 20% more prompt tokens | Dropped |
| v2c-conventions: query-style rules in the prompt (return only what is named, `COUNT(*)`, plain `JOIN`, no id-to-name joins) | The 50 questions that fail for these reasons, 3 runs against 3 control runs | Passes 7.0 to 12.0 of 50; about 3 of the 5 come from the extra-column rule, the other rules had no measurable effect | Not adopted: small gain, and a risk of breaking predictions that are correct today |
| A probe flag on `ExecuteSQL` | Not built | It would affect about 4 questions (3 of the 69 failures on the 149, 1 of the 125 left on the 885) | Dropped |



## How the agent works

The agent runs a ReAct loop with a limit of 12 turns. Each turn the model writes a short thought and calls one tool; only the first tool call in a turn is executed. The prompt holds the schema (tables and foreign-key lines) and two worked examples. The model is DeepSeek, called at temperature 0 with thinking mode off and strict tool schemas.

| Tool | What it does | Deterministic part |
| --- | --- | --- |
| `search_column` | Takes short descriptions of the columns the question needs and returns the closest columns with table, type and three sample values. | MiniLM embeddings ranked by cosine similarity. |
| `search_value` | Takes a string from the question, optionally limited to a table and column, and returns stored values that match parts of the string, with their table and column. | Searches the database contents directly. |
| `FindShortestPath` | Takes start and end columns and returns the join conditions that connect them. | Shortest path over a graph built from foreign keys and same-table links. |
| `ExecuteSQL` | Runs the query on SQLite and returns rows or the error message. Results over 10 rows are truncated for the model. | The database engine. |
| `Done` | Ends the run and submits the last executed query. | None. |

The model decides which tool to call and writes the SQL. Every tool output comes from code, so the model reads facts about the database and does not have to recall them. Model-written SQL runs through `safe_sql.py`: it must parse as one read query, the database file is opened read-only, and a time limit aborts long queries.

## What the tools fix: ten questions

Many of the errors in the Part 1 failure taxonomy are grounding errors: a value spelled differently in the database than in the question, a join that produces hidden duplicates, a column or table that does not exist. An agent that can query the database can fix these, because the correction comes from the data and not from the model's guess. The agent does not fix interpretation errors, where the question or the gold query can be read in more than one way.

The ten dev questions below were chosen from the fine-tuned model's failures. They show which kinds of errors the tools remove. They are not an accuracy figure; the full-set numbers are above. Each row links to the full log of the agent's run in [`runs/`](runs/).

| Index | Category | 85.59% model | Agent | Log |
| --- | --- | --- | --- | --- |
| 75 | 1, cardinality | Wrong | Correct in the logged run, no DISTINCT in a later run | [run_75](runs/run_75.txt) |
| 6 | 2, wrong column | Correct | Correct | [run_6](runs/run_6.txt) |
| 89 | 3, hallucination | Correct | Values match, alias differs from gold | [run_89](runs/run_89.txt) |
| 147 | 4, wrong table | Wrong | Correct | [run_147](runs/run_147.txt) |
| 439 | 5, aggregation semantics | Wrong | Correct in the latest run, wrong in an earlier run | [run_439](runs/run_439.txt) |
| 798 | 5, aggregation semantics | Wrong | Wrong (extra NULL filter from a prompt rule, aliases) | [run_798](runs/run_798.txt) |
| 744 | 6, set operations | Wrong | Correct | [run_744](runs/run_744.txt) |
| 113 | 7, case sensitivity | Wrong | Correct | [run_113](runs/run_113.txt) |
| 549 | Value spelling | Wrong | Correct | [run_549](runs/run_549.txt) |
| 533 | Loose gold query | Wrong | Wrong (gold ignores the semester) | [run_533](runs/run_533.txt) |

### Example: question 549

Question: find the last name of the students who currently live in the state of North Carolina but have not registered in any degree program.

| Turn | Action | Output | What it contributed |
| --- | --- | --- | --- |
| 0 | `search_column` for last name, state, degree program | Candidate columns | Real column names for all three concepts. |
| 1 | `FindShortestPath` from `Students.last_name` to the state and degree program columns | `Students.current_address_id = Addresses.address_id`, `Students.student_id = Student_Enrolment.student_id` | The join columns for three tables came from the foreign-key graph. |
| 2 | `ExecuteSQL` with `state = 'North Carolina'` | Empty result | The agent treated an empty result as a sign that the value might be wrong. |
| 3 | `search_value` for "North Carolina" | `'NorthCarolina'` | The database supplied the stored spelling. |
| 4 | `ExecuteSQL` with `state = 'NorthCarolina'` | Gleichner, Weimann | The corrected query returned rows and matches gold. |

The spelling cannot be inferred from the question or the schema. Full log: [run_549](runs/run_549.txt).

## Caveats

- Each system has one full-set run. Run-to-run noise is a few questions: on the 149-question slice, agent v1 passed 80 in the baseline run and 82 in the full run.
- The cause shares come from reading SQL, not from running it, and a question can have a second cause.
- The agent uses a much larger model than the 8B fine-tune, so model size and tools are not separated. A no-tools run of the same model has not been done.
- The ten-question table is one saved run per question at temperature 0, and runs are not fully repeatable. In a later run the agent dropped DISTINCT in question 75, and it answered question 439 correctly after an earlier wrong run.
- The "Execution match" lines in the logs in `runs/` come from an older version of `agent_demo.py` and do not use `evaluator.py`.
- Some gold queries are loose, as in question 533, and some are wrong for the stored data, as in `flight_2`.

## Setup

```bash
python -m venv .venv
source .venv/bin/activate        # Windows Git Bash: source .venv/Scripts/activate
pip install -r requirements.txt
```

Download Spider 1.0 and point the scripts at its `database` folder:

```bash
export SPIDER_DB_PATH=/path/to/spider/database
export DEEPSEEK_API_KEY=...      # your DeepSeek key
```

Build the schema lookup once. It writes `spider_schema_lookup.pkl`:

```bash
python preprocessing.py
```

## Run

Run specific dev questions and print each trace:

```bash
python agent_demo.py --index 549
python agent_demo.py --index 75 147 744 2>&1 | tee runs/new_runs.txt
```

Search random dev questions for runs that were correct, used `FindShortestPath` and recovered from an SQL error:

```bash
python agent_demo.py --showcase 2
```

Optional environment variables: `DEEPSEEK_MODEL` (default `deepseek-flash`), `DEEPSEEK_STRICT=0` to use the stable endpoint without strict tool schemas, `SPIDER_DEV_JSON` for the path to `dev.json`, `SCHEMA_PKL_PATH` for the lookup file.

## Reproduce the full-set evaluation

Run the agent on the whole dev set. This writes `runs_eval/<tag>/` with the predictions, the gold queries, every trace and the token cost. A full run cost about $0.40 with DeepSeek.

```bash
python -c "print('|'.join(map(str,range(1034))))" > all_1034.txt
python run_batch.py --ids-file all_1034.txt --tag full_v1 --max-cost 2
```

Score a run with the official test-suite evaluator (clone [test-suite-sql-eval](https://github.com/taoyds/test-suite-sql-eval) and download its databases). It writes `runs_eval/<tag>/official_per_question.csv` with the result of each question in three modes, including the dev db alone:

```bash
python score_per_question.py --run runs_eval/full_v1 --eval-dir /path/to/test-suite-sql-eval
```

See why a question fails on an altered copy of the data:

```bash
python variant_diff.py --run runs_eval/full_v1 --ids "529|941" --show 3 --rows 6
```

The prompt versions are kept as tags and branches (see below). To run an older version, check it out detached, then switch back:

```bash
git switch --detach v2a-prompt
git switch -                      # back to where you were
```

The v1 and v2a runs use the original schema lookup: `SCHEMA_PKL_PATH=spider_schema_lookup_v1.pkl`.

## Run the service

The demo service wraps the agent in a FastAPI app (`api.py`) with a daily limit per visitor and for the whole demo, a cap on concurrent runs, and the read-only SQL checks in `safe_sql.py`. The Dockerfile builds a CPU-only image with the embedding model inside it:

```bash
docker build -t sql-agent .
docker run -p 7860:7860 -e DEEPSEEK_API_KEY=... sql-agent
```

Limits are set with `DAILY_PER_CLIENT`, `DAILY_GLOBAL`, `MAX_CONCURRENT`, `SLOT_WAIT_S` and `TRUSTED_PROXY_HOPS`. Run one worker only: the counters live in memory.

## Versions

| Version | Where | What it is |
| --- | --- | --- |
| v1 | tag `v1-baseline` | The production prompt: two worked examples and the plain schema. |
| v2a | branch `v2a-prompt` | System prompt with an exact-columns rule. Tested, not shipped. |
| v2b | branch `v2b-metadata` | Column profile metadata in the tool output and prompt. Dropped. |
| v2c-conventions | branch `v2c-conventions` | Query-style rules, branched from v2a. Not adopted. |

## Files

| File | Purpose |
| --- | --- |
| `preprocessing.py` | Builds the column-level schema lookup, embeddings and column graph. |
| `runtime_tools.py` | The four tools the agent calls. |
| `exemplars.py` | The two worked examples placed in the prompt. |
| `evaluator.py` | The execution-accuracy check from the Part 1 notebook, plus a values-only check. |
| `agent_demo.py` | The agent loop and the command-line runner. |
| `run_batch.py` | Runs the agent on a list of dev questions and writes a run folder. Resumable. |
| `score_per_question.py` | Scores a run folder with the official evaluator, per question. |
| `variant_diff.py` | Shows on which altered database a prediction and gold disagree. |
| `api.py`, `limits.py`, `safe_sql.py`, `Dockerfile` | The demo service, its limits and its read-only SQL checks. |
| `runs/` | Full logs of the ten runs used in the write-up. |
| `runs_eval/` | Run folders of the evaluation: v1 and v2a on the full set, the fine-tuned model's predictions, and the 149-question and 50-question experiments. |
