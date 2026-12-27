# NetDoctor AI

**Why is the app slow?** NetDoctor checks the service and its network link, explains what the evidence supports, pauses for a decision and measures the result. The entire project uses Python. The lab runs on a laptop with Docker and uses local MiniLM embeddings. Cloud export and generative inference are optional.

[17-page report](NetDoctor-AI-Project-Report.pdf) · [Original walkthrough](NetDoctor-demo.mp4) · [30 Docker trials](benchmarks/docker30.json) · [Two-model comparison](benchmarks/model-comparison.md)

## Start the lab

Use Docker Desktop in Linux container mode or a Linux host with Docker Compose, cgroup v2 and netem support. Run from this folder. The first build downloads packages and the MiniLM weights.

```sh
docker compose up --build
```

Open [NetDoctor on localhost](http://localhost:8517). Only the dashboard has a published port, bound to loopback. For a background launch use `docker compose up -d --build --wait`. Stop the project with `docker compose down`. The named history volume persists.

1. Choose **app-node** and **Network delay**. Select **Run diagnosis**. The lab applies a temporary traffic rule inside that container.
2. Compare latency with CPU, memory, packet loss and the TCP handshake under **Probe details**. Review the proposed action. Overview cards refresh every 15 seconds in the live lab. **Refresh** takes another snapshot.
3. Choose **Approve & verify**. The graph removes only that delay, takes another sample and checks every threshold. **Decline** leaves the exercise untouched. Select **Diagnose** in **Inspect only** mode to reconsider.
4. Run the same exercise again. **Runbook and prior fixes** includes the earlier verified case. Inspect the SQL summary under **Incident history**.
5. Open **Download or export report** for a sanitized JSON file. Uploading is optional and requires a separate checkbox and click.

**Live exercises expire after two minutes.** If an approval expires, refresh and inspect again. The dashboard is a single-operator lab. Keep it local. LangGraph’s AsyncSqliteSaver stores pending interrupts in the history volume. A fresh dashboard reconnects a matching incident to its thread. A conditional SQL update allows only one decision. A missing or changed live ticket invalidates the old approval when the node is reachable. Restarting the monitor does not extend the ticket.

### Run without Docker

Use Python 3.12 in a virtual environment. The following commands run from an activated environment. In this Windows workspace you can also use `.venv\Scripts\python.exe` in place of `python`.

```sh
python -m pip install -r requirements.txt
python -m streamlit run app.py --server.address 127.0.0.1 --server.port 8518
```

The first Python run downloads MiniLM to data/models. Open [replay mode](http://localhost:8518). It uses deterministic sample measurements, with the same graph, SQL, MCP tools and approval screens. It has its own history. Declined sample exercises persist until approved or the replay session ends.

## How the pieces work

```mermaid
flowchart LR
    U[Streamlit] --> G[Python / LangGraph]
    G --> R[Read-only MCP tools]
    R --> A[app-node]
    R --> B[cache-node]
    R --> C[db-node]
    A -. ICMP and TCP .-> B
    B -. ICMP and TCP .-> C
    C -. ICMP and TCP .-> A
    R --> S[(SQLite history)]
    G --> K[(ChromaDB runbooks)]
    K --> O[Optional Ollama opinion]
    O -->|Disagreement| M[Manual review]
    G -->|Eligible proposal| I{Human approval}
    I -->|Yes| W[One recovery tool]
    W --> V[Fresh measurements]
    V --> S
    V -->|Verified only| K
    I -->|No| D[Record decline]
    U -->|Opt-in export| P[Private S3 reports]
```

- **Linux and Python** — Three lightweight Python service stand-ins play the app, cache and database roles. Each exposes a private probe endpoint. Independent control and probe networks keep test conditions off the control path. The collector uses `asyncio.gather` and bounded worker calls. Container CPU and memory come from cgroup v2. Process CPU time and TCP socket counts come from `/proc`. A dedicated 32 MiB memory-backed scratch mount isolates the disk exercise. This lab measures infrastructure signals. It does not run a production application, cache or database workload.
- **SQL** — SQLite stores devices, resource samples, network samples and incidents. [The analytics query](netdoctor/store.py) uses standard SQL joins, a CTE, aggregation, CASE, GROUP BY and HAVING. The exact sample ID joins each incident to one pair of measurements. SQLite-specific setup and insert syntax are isolated from analytics.
- **Agent workflow** — [LangGraph](netdoctor/workflow.py) gets evidence and verified history via in-process MCP sessions. A threshold policy chooses a diagnosis from measurements alone. Missing or conflicting signals request review. The graph uses a LangGraph interrupt and a one-time approval before registering a recovery tool. The node independently checks the lab key, exercise ticket and action. The model never selects an executable command.
- **Retrieval and Gen AI** — [ChromaDB](netdoctor/knowledge.py) stores six authored runbooks and verified fixes. Local all-MiniLM-L6-v2 embeddings use ONNX on CPU, 384 dimensions and cosine distance in a new support_minilm_v1 collection. SQL limits historical references to three recent verified incidents on the same node with the same issue. Missing verified entries are reindexed on demand. An optional Ollama model independently reads all six guides and can flag a disagreement for review.
- **Cloud fundamentals** — [Report export](netdoctor/reports.py) uses an allowlist of measurements, fixed node aliases, status and diagnosis. Process names, free text, tickets and credentials stay out. The [CloudFormation template](aws/reports.yaml) defines a private bucket, SSE-S3, 30-day object expiration and a managed policy for GetObject and PutObject under `reports/`. Downloads use five-minute pre-signed links.

## Controlled faults

| Lab condition | How the node generates it | Diagnostic rule |
| --- | --- | --- |
| CPU saturation | One bounded stress-ng CPU worker | CPU ≥ 80% of one core |
| Memory pressure | A temporary stress-ng allocation inside a 256 MiB limit | Memory ≥ 70% |
| Scratch disk full | A 30 MiB file on the dedicated mount | Usage ≥ 85% |
| Delay and jitter | tc netem on the peer-facing interface | Mean round trip ≥ 90 ms |
| Packet loss | tc netem drops a random share of test traffic | Loss ≥ 5% across 20 probes |
| DNS failure | A lookup of a deliberately missing service name | Name resolution fails |

Only the three disposable services receive NET_ADMIN and NET_RAW. They have read-only root filesystems, resource limits and no published ports. The probe code accepts fixed exercises and fixed recovery actions. There is no Docker socket mount or arbitrary command interface. The DNS exercise changes only the name queried by the probe. Thresholds are specific to this lab.

## Reproduce the evaluation

Run the first four commands in the project Python environment. The saved scoring command uses only the standard library. Use the last two commands with the live lab running and the three services idle.

```sh
python -m pytest -q
python -m netdoctor.evaluate
python -m netdoctor.score
python -m netdoctor.compare
docker compose exec -T monitor python -m netdoctor.evaluate --live
docker compose cp monitor:/data/history/docker30.json benchmarks/latest.json
```

All 56 tests passed locally, including three paired-comparison tests. The earlier 53-test suite also passed in the Linux monitor. Replay passed 30/30. CI is configured for pytest, replay, saved scoring and Compose validation. Live experiments are separate.

### Rule-based Docker study

The [expanded repeat run](benchmarks/docker30.json) used no generative model. The harness approves only its own matching single-fault action and ticket. For the other conditions it requires that the graph offer no action. The harness separately removes any injected controls and checks health. That cleanup earns no recovery credit.

| Experiment | Observed result |
| --- | --- |
| Six single faults × three nodes | 18/18 correct and recovery verified |
| Two idle rounds × three nodes | 6/6 healthy |
| CPU 74.4%, disk 84.4%, latency 85.16 ms in three separate trials | 3/3 healthy |
| CPU + disk, CPU + delay, disk + delay on the same node per trial | 3/3 manual review, zero proposals |
| Decision time across all 30 | Mean 1.116 s, excluding injection, approval and recovery |

The [first expanded attempt](benchmarks/docker30-initial.json) passed 29/30. During memory allocation the probe saw CPU at 100% and memory at 60.6%. The harness declined the CPU proposal. The node now waits up to four seconds for memory use to reach 185 MiB during setup. The evaluator also checks whether the intended stimulus was measured. Detection thresholds stayed unchanged. These observations cover one host, with zero alarms in nine controls. They cannot establish a production false-alarm rate.

### Verify a pending decision across a restart

With the default monitor and idle nodes, run the following within two minutes. Use a fresh `restart-test-*` directory for each attempt. The final phase approves only the exercise created by the first phase.

```sh
docker compose exec -T -e PYTHONPATH=/app -e DATA_DIR=/data/history/restart-test-demo monitor python tests/restart_probe.py before
docker compose restart --no-deps monitor
docker compose exec -T -e PYTHONPATH=/app -e DATA_DIR=/data/history/restart-test-demo monitor python tests/restart_probe.py after
```

The [recorded restart](benchmarks/restart.json) retained the same graph start, incident and 158.23 ms measurement. Approval reduced the delay to 0.09 ms and left no pending decision. This covers an unanswered interrupt. An interruption while executing a change still requires inspection. The [original demonstration](benchmarks/walkthrough.json) and illustrated video show a separate latency incident and its repeat.

## Choosing a model for operator advice

**Qwen 2.5 7B produced 13 faithful answers out of 18.** The 1.5B model produced three in both the original CPU run and a repeat on the same laptop as 7B. The 7B result gained 11 cases, lost one and tied on six. Its median response took 5.14 seconds longer than the 1.5B repeat. Choose 7B for optional advice where the extra memory and wait are acceptable. Keep rules and explicit approval in charge of repairs.

| Raw result before dashboard checks | 1.5B original | 1.5B repeat | 7B |
| --- | ---: | ---: | ---: |
| Structured replies | 18/18 | 18/18 | 18/18 |
| Correct issue | 8/18 | 8/18 | 15/18 |
| Faithful explanation | 3/18 (16.7%) | 3/18 (16.7%) | 13/18 (72.2%) |
| Existing citation ID | 18/18 | 18/18 | 18/18 |
| Relevant guide | 8/18 | 8/18 | 17/18 |
| Supported structured citation | 7/18 | 8/18 | 16/18 |
| Median response including the first request | 26.68 s | 2.78 s | 7.92 s |

The [case-by-case comparison](benchmarks/model-comparison.md) shows the unfiltered replies and reasons. See the [original paired results](benchmarks/comparison.json), [repeat paired results](benchmarks/comparison-repeat.json) and the [18 original measurements](benchmarks/docker.json). Each run has a raw JSON file, an evidence-bound review and a score file. The filename stems are `qwen`, `qwen15-repeat` and `qwen7b`.

**Frozen inputs.** Each request contained the same question, seven measurements, thresholds, six ordered guides and output schema. The model saw neither the injected condition nor the rule result. All runs used Q4_K_M weights, temperature 0, seed 42, a 3,072-token context and a 200-token response limit. MiniLM separately ranked the expected guide first for 6/6 paraphrases. The paired experiment reused the saved guide text and order, so those searches were not repeated or counted as new retrieval tests.

**Scoring.** One AI assistant reviewed each response against the same rubric without independent human adjudication. Faithfulness requires a correct issue, exact abnormal value and unit or a failed lookup, at least one supported diagnostic check and no unsupported facts or advice. A citation gets support credit when a supplied guide for the actual fault supports a suggested check. The citation denominator counts IDs in the structured citations array. A missing reply fails the case. A missing citation cannot earn coverage.

**Failures matter.** In cases 10 and 16, 7B confused round-trip time with TCP timing. In case 11 it gave only a number. In case 12 it missed the DNS failure that 1.5B caught. In case 17 the structured citation correctly named the packet-loss guide while the answer named the CPU guide, so the explanation failed. The results show that this fixed prompt can support stronger answers. They cannot establish a ceiling for 1.5B, separate model size from other differences in weights or predict results on healthy and compound cases.

**Run history.** The first CPU experiment used Alpine ollama-0.17.7-r1, whose API returned 0.0.0. Its first answer took 97.875 seconds after a separate pilot timed out at 75 seconds. A [7B startup attempt](benchmarks/qwen7b-load-failure.json) had insufficient memory and returned zero answers. The completed 7B run repeated all 18 after temporary workers were released. Both attempts remain available. First requests include loading time.

### Reproduce the paired experiment

Use a local Ollama service with enough memory for the 7B model and an activated project environment. The default 3 GiB CPU-only Compose service is sized for 1.5B. The completed reruns used the same Windows host, Ollama 0.17.7 and an RTX 3050 Laptop GPU with 4 GiB of VRAM. The 1.5B weights fit on the GPU. The 7B run placed 13 of 29 layers on the GPU and used system memory for the remainder. Compare response times as observations on this machine.

Recalculate the existing reviews without loading a model.

```sh
python -m netdoctor.compare
python -m netdoctor.compare --baseline qwen15-repeat
```

For fresh replies, use PowerShell with Ollama running locally and both models available. Choose unused filenames to preserve earlier evidence.

```powershell
ollama pull qwen2.5:1.5b
ollama pull qwen2.5:7b
$env:OLLAMA_HOST = "http://127.0.0.1:11434"
$env:OLLAMA_TIMEOUT = "600"
$env:OLLAMA_MODEL = "qwen2.5:1.5b"
python -m netdoctor.model_eval --frozen benchmarks/qwen.json --output benchmarks/new-small.json
ollama stop qwen2.5:1.5b
$env:OLLAMA_MODEL = "qwen2.5:7b"
python -m netdoctor.model_eval --frozen benchmarks/qwen.json --output benchmarks/new-large.json
ollama stop qwen2.5:7b
python -m netdoctor.score --raw benchmarks/new-small.json --template benchmarks/new-small-review.json --rubric-from benchmarks/qwen-review.json
python -m netdoctor.score --raw benchmarks/new-large.json --template benchmarks/new-large-review.json --rubric-from benchmarks/qwen-review.json
```

Grade the new replies against their saved evidence. Complete the three fields `faithful`, `supported_ids` and `note` for each answer. The templates copy the criteria without copying judgments. Recompute the paired changes with `python -m netdoctor.compare --baseline new-small --candidate new-large`. The comparator rejects differences in case order, telemetry, guides, prompts, settings or rubrics. The first 1.5B run recorded the prompt, guides, seed and temperature. Its remaining options and thresholds come from the original request builder. New runs also archive the schema and thresholds.

### Run a standalone Docker model study

Start the base lab first. The optional overlay adds a CPU-only Ollama service with no published port. The first pull downloads the model. Keep the local `data/ollama` directory private. It contains model files and Ollama state.

```sh
docker compose -f docker-compose.yml -f compose.ollama.yml up -d --build ollama
docker compose -f docker-compose.yml -f compose.ollama.yml exec -T ollama ollama pull qwen2.5:1.5b
docker compose -f docker-compose.yml -f compose.ollama.yml run --no-deps --rm -e OLLAMA_TIMEOUT=300 -v "./benchmarks:/evidence:ro" monitor python -u -m netdoctor.model_eval --source /evidence/docker.json --output /data/history/new-model.json
docker compose cp monitor:/data/history/new-model.json benchmarks/new-model.json
python -m netdoctor.score --raw benchmarks/new-model.json --template benchmarks/new-review.json
```

Fill in `faithful`, `supported_ids` and `note` for each new answer after comparing it with the readings and cited text. Keep the evidence unchanged. The scorer rejects incomplete reviews or reviews tied to different replies. Use a separate file for each trial.

```sh
python -m netdoctor.score --raw benchmarks/new-model.json --review benchmarks/new-review.json --output benchmarks/new-scores.json
```

### Optional model in Streamlit

To enable Qwen on the dashboard after pulling the model, run `docker compose -f docker-compose.yml -f compose.ollama.yml up -d --build monitor`. To return to the default, unset OLLAMA_MODEL and run `docker compose up -d --no-deps monitor`. To stop the entire project including Ollama, run `docker compose -f docker-compose.yml -f compose.ollama.yml down`. For local Python replay, set OLLAMA_MODEL to the installed name. OLLAMA_HOST defaults to http://127.0.0.1:11434 outside Docker.

For a single flagged issue, model failure, disagreement, a bad reference or a missing reading sends the investigation to manual review. Healthy and compound decisions stay with the policy. The model cannot grant approval. The overlay allows 105 seconds for generation. Live exercises still expire after two minutes. A slow response may leave too little time to approve.

An [offline dashboard replay](benchmarks/dashboard-replay.json) checks the UI with the 18 recorded answers. Run `python tests/dashboard_audit.py` from the project environment. The replay substitutes recorded measurements and responses, compares the supplied documents and declines every proposal. For the original 1.5B results, the checks withheld 13 proposals and showed five to the operator. Cases 1 and 13 still included misleading comparisons. The filter cannot guarantee truth. The Ollama experiment and Streamlit replay were separate tests.

## Export to AWS

The project creates no AWS resources on startup. The template is optional and can incur charges if deployed. Its bucket is retained on stack deletion. Attach the output managed policy to a dedicated role. For local replay use an authorized short-lived AWS profile, set `REPORT_BUCKET` and `AWS_DEFAULT_REGION`, then restart Streamlit. For a container provide temporary credentials via your existing runtime credential provider. Compose deliberately omits the host credentials directory and AWS keys. Review the JSON in the dashboard and approve each upload. Treat a pre-signed link as private until it expires.

## Portfolio focus

| Target | What to demonstrate |
| --- | --- |
| Qualcomm agent development | MCP, a LangGraph approval interrupt, retrieved incident memory, tool regression tests and measured model and citation quality |
| Amazon SDE | Concurrent collection, isolation of failures, SQL data modeling, timeouts and controlled measurements |
| Rubrik CPD | Reproduce a bottleneck, isolate it, test the fix and show the before/after trace |
| Accenture infrastructure operations | Linux monitoring, incident triage, approval, verification and report handling |

This Python project targets software, AI and infrastructure roles. It does not demonstrate C++, kernel drivers, cellular standards or embedded firmware.

**Suggested résumé line after you reproduce the run**

Built a Python diagnostic lab with LangGraph, MCP, SQLite and MiniLM. Verified 18 recoveries, observed zero alarms across nine controls and routed all three compound faults to review in a 30-trial Docker run. Compared two Qwen models on identical snapshots, improving explanation faithfulness from 3/18 to 13/18 at the cost of 5.14 seconds in median response time.
