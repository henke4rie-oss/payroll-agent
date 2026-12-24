# FEATURE_MAP: payroll-agent
<!-- For AI agents. Read this before searching. Paths are repo-relative; `file::name` = symbol in file. -->
<!-- Keep it true: when a feature changes, update its block in the same commit, then run `python scripts/check_feature_map.py`. -->
<!-- map-ignore: tests/ -->
<!-- Block keys: does, entry, consts (tunable values), files, flow, tests, status, gotchas. map-ignore only skips coverage; every path here, tests included, is still checked. -->
**Values:** all constants and settings with readers, copies, tests and UNREAD flags: `TUNABLES.md` (from `scripts/gen_tunables.py`; CI fails if stale). Check it before changing a value.

**What:** LLM payroll assistant ("Penny") for SA small businesses: the model picks one of 3 tools and its arguments; deterministic `Decimal` code (SARS 2026/27 tables) makes every number; every data change needs a human yes and goes to an audit log. Terminal CLI + FastAPI web chat.
**Stack:** Python 3.10+ (uses `X | None`), `openai` client against Groq's OpenAI-compatible API, Pydantic 2, FastAPI + uvicorn, python-dotenv, pytest. Web page = plain ES module + CSS, no build step.
**Run:** CLI `python main.py` (`--stats` or `PAYROLL_STATS=1` for timings/tokens). Web `uvicorn web.server:app --port 8000`. Both need `LLM_API_KEY` (from `.env`, template `.env.example`).
**Test:** `python -m pytest` (fake model, no key). Live eval (real tokens): `python -m evals.run [--only id1,id2] [--save NAME]`.
**State on disk:** employees `payroll_agent/employees.json` (edited in place by CLI approvals). CLI writes `audit_log.json` and `approved_payslips.json` in the current working directory (gitignored). Web sessions use a temp dir per session (prefix penny-), deleted on expiry. Eval `--save` writes evals/results/NAME.json (gitignored, made on demand).
**Env:** `LLM_API_KEY` (required), `LLM_MODEL`, `LLM_BASE_URL`, `LLM_TIMEOUT`, `PAYROLL_STATS`, `EVAL_TPM`.

## Index
| ID | Feature | Status | Entry |
|---|---|---|---|
| F1 | Tax engine (PAYE, UIF, SDL) | done (ETI stub) | `payroll_agent/engine.py::calculate_payroll` |
| F2 | Employee store, name matching, audit log | done | `payroll_agent/store.py::EmployeeStore` |
| F3 | Internal tool functions (read + write) | done | `payroll_agent/tools.py::build_toolbox` |
| F4 | Model-facing tools (3 merged tools) | done | `payroll_agent/tools.py::employee_pay` |
| F5 | Human approval gate | done | `payroll_agent/tools.py::update_employee` (pattern in every write tool) |
| F6 | Agent loop + tool gating | done | `payroll_agent/agent.py::run_agent` |
| F7 | Code-written replies (no 2nd model call) | done | `payroll_agent/agent.py::_format_reply` |
| F8 | LLM client, tool schemas, retries | done | `payroll_agent/llm.py::ChatLLM` |
| F9 | Terminal CLI | done | `main.py::main` |
| F10 | Web server: sessions, pause/replay approval | done | `web/server.py::create_app` |
| F11 | Web page (Chat, Team, Activity) | done | `web/static/app.js` |
| F12 | Live eval harness | done | `evals/run.py::main` |

## Where to change X
| To change | Edit | Also touch |
|---|---|---|
| Tax brackets, rebates, thresholds, UIF ceiling, SDL rate | `payroll_agent/tax_tables/2026_27.json` | `tests/test_tools.py` (hand-worked figures), `evals/cases.json` expected amounts |
| Allowed age range (16-100) / payroll maths | `payroll_agent/engine.py::calculate_payroll` (`age < 16 or age > 100` -> ValueError) | `tests/test_tools.py` |
| Rebate/threshold ages (65, 75) | `payroll_agent/engine.py::calculate_rebates` (`>= 65` secondary, `>= 75` tertiary) AND `payroll_agent/engine.py::get_tax_threshold` (same cut-offs, own copy) | amounts in `payroll_agent/tax_tables/2026_27.json` (`rebates`, `tax_thresholds` keys under_65/age_65_to_74/age_75_and_over); `payroll_agent/agent.py::_change_reply` hard-codes `old < 65 <= new` / `old < 75 <= new` notes; `tests/test_agent.py` expects "Age 65+ adds the secondary rebate." |
| Weeks per year (52) | `payroll_agent/tools.py::_periods_per_year` (week 52, day `52 * days_per_week` with days 1-7, month 12, year 1) | `payroll_agent/tools.py::employee_pay` inline copies `salary * 52 / 12` and `salary * days_per_week * 52 / 12`; text "52 weeks" in `payroll_agent/agent.py::PERIOD_PHRASE` and `payroll_agent/agent.py::PERIOD_LABEL`; `tests/test_agent.py` expects "averaged over 52 weeks" and `1000 * 5 * 52 / 12`. 4 code edits + tests |
| Fields a user may edit (e.g. add sdl_exempt) | `payroll_agent/tools.py::EDITABLE_FIELDS` (`{"gross_monthly", "age"}`) | `payroll_agent/tools.py::update_employee` (validates only age via `_whole_age` or else salary via `_positive_salary`; non-salary shown with `str`), `payroll_agent/tools.py::change_employee` (model tool: only `age`/`gross_monthly` args, builds `given` from those two; docstring says "age or salary"), `payroll_agent/agent.py::_change_reply` (words only salary vs age + rebate notes), `web/server.py::describe_entry` (Activity label: "Salary" else field capitalised), `payroll_agent/agent.py::SYSTEM_PROMPT` (tells the model what-ifs take "age or salary"), `tests/test_updates.py`. `sdl_exempt` is already stored and read by `_payslip` |
| Name rules (chars, 60 max) | `payroll_agent/store.py::NAME_PATTERN`, `payroll_agent/store.py::check_name` | `tests/test_new_tools.py` |
| Typo suggestions / partial or possessive matching | `payroll_agent/store.py::EmployeeStore.find`, `payroll_agent/store.py::_name_variants` | `tests/test_tools.py`, `tests/test_new_tools.py` |
| What the model may call / tool descriptions | `payroll_agent/tools.py::build_toolbox` (`model_tools` dict; docstrings ARE the model's tool descriptions) | `payroll_agent/tools.py::READ_ONLY_TOOLS`, `payroll_agent/tools.py::WRITE_TOOLS`, rerun eval |
| Figures/periods the tools accept | `payroll_agent/tools.py::Figure`, `payroll_agent/tools.py::Period`, `payroll_agent/tools.py::FIGURES` | `payroll_agent/agent.py::LABELS`, `payroll_agent/agent.py::PERIOD_PHRASE` |
| System prompt | `payroll_agent/agent.py::SYSTEM_PROMPT` | rerun `evals/run.py` (prompt edits have hurt accuracy before) |
| Step limit | `payroll_agent/agent.py::MAX_STEPS` 6 (int, model calls); reader `run_agent` (`for step in range(1, MAX_STEPS + 1)`, `else` -> "Stopped after {MAX_STEPS} steps without a final answer.") | tests: `tests/test_agent.py` asserts `llm.step_calls == MAX_STEPS`; copy: `README.md` "maximum 6 steps" |
| Chat memory length | `payroll_agent/agent.py::MAX_CONVERSATION_MESSAGES` 8 (int, messages = last 4 Q/A pairs); reader `payroll_agent/agent.py::_remember_conversation` (`del conversation_history[:-MAX_CONVERSATION_MESSAGES]`; via `remember` too). History lists: CLI one list in `main.py::main`; web per-session `Session.history` in `web/server.py` (passed as `conversation_history=session.history`) | tests: `tests/test_agent.py` hardcodes `len(conversation_history) == 8`; copy: `README.md` "last 4 exchanges" |
| When the write tool is offered | `payroll_agent/agent.py::WRITE_INTENT`, `payroll_agent/agent.py::_tools_for` | `tests/test_agent.py` |
| Reply wording for figures, rankings, totals, changes | `payroll_agent/agent.py::_employee_reply`, `payroll_agent/agent.py::_team_reply`, `payroll_agent/agent.py::_change_reply` | `tests/test_agent.py` |
| Greeting reply (no model call) | `payroll_agent/agent.py::GREETING`, `payroll_agent/agent.py::GREETING_REPLY` | `tests/test_web.py` |
| Model, provider URL, timeout | `payroll_agent/llm.py::DEFAULT_MODEL`, `payroll_agent/llm.py::DEFAULT_BASE_URL`, `payroll_agent/llm.py::DEFAULT_TIMEOUT_SECONDS` (or env) | `.env.example`, `README.md` |
| Sampling params (temperature 0.2, top_p 0.7, reasoning low) | `payroll_agent/llm.py::ChatLLM.step` | rerun eval |
| Retry codes / attempts / backoff / timeout | `payroll_agent/llm.py::MAX_ATTEMPTS` 4 (int, calls incl. first), `payroll_agent/llm.py::RETRY_CODES` {429, 500, 502, 503, 504} (int HTTP); backoff inline `2 ** attempt` s (2, 4, 8). reader `payroll_agent/llm.py::with_retry` (only caller `ChatLLM.step`): also retries `APIConnectionError` (incl. timeouts); never a 429 with insufficient_quota / quota exceeded / daily limit, nor other 4xx. Client `max_retries=0`; timeout env `LLM_TIMEOUT` else `payroll_agent/llm.py::DEFAULT_TIMEOUT_SECONDS` 60.0 s | tests: `tests/test_retry.py` (imports MAX_ATTEMPTS; asserts waits == [2, 4], calls == MAX_ATTEMPTS). README prose names no numbers |
| Web session limits, CSP headers | `web/server.py::SESSION_TTL_SECONDS` (`2 * 60 * 60` = 7200 s idle), `web/server.py::MAX_SESSIONS` (50); both enforced in `web/server.py::get_session` (nested in `create_app`: every request closes sessions idle > TTL; when full, evicts least-recently-used), CSP in `create_app` (`security_headers`) | `tests/test_web.py` |
| Chat message length (500) | `web/server.py::ChatRequest` (`max_length=500`) | `web/static/index.html` (`maxlength="500"` on the input) |
| Suggestion chips on the page | `web/static/app.js` (`EVERYDAY`, `SAFEGUARDS`) | README "Meet Penny" |
| Add an eval case | `evals/cases.json` (keys: id, turns, contains, not_contains, any_of, no_money) | `evals/run.py::grade` if a new key |

## F1 Tax engine
does: monthly payroll for one person from gross + age with exact `Decimal`, ROUND_HALF_UP to cents: annualise x12, bracket tax, age rebates (65+ secondary, 75+ tertiary), age tax threshold, PAYE = annual/12, UIF capped at monthly ceiling, SDL 1% unless exempt, net = gross - PAYE - employee UIF, employer cost.
entry: `payroll_agent/engine.py::calculate_payroll` (returns dict of Decimals + `marginal_rate`, `is_below_threshold`)
files: `payroll_agent/engine.py` (`round_cents`, `load_tax_table`, `calculate_rebates`, `get_tax_threshold`, `calculate_annual_tax_before_rebates`, `calculate_annual_paye`, `calculate_uif`, `calculate_sdl`, `calculate_eti`, `validate_sa_id`), `payroll_agent/tax_tables/2026_27.json` (brackets, rebates, tax_thresholds, uif, sdl)
consts: `payroll_agent/engine.py::TAX_TABLE` (loaded once at import from 2026_27.json; read by calculate_rebates, get_tax_threshold, bracket tax, UIF, SDL); age bounds 16-100 inline in `calculate_payroll`; ages 65/75 inline twice: `calculate_rebates` and `get_tax_threshold` (third copy in `payroll_agent/agent.py::_change_reply`)
tests: `tests/test_tools.py` (expected values hand-worked from the SARS table)
status: `calculate_eti` is a stub returning 0. `validate_sa_id` (Luhn + birth date/gender/citizen) exists but nothing calls it.
gotchas: copied from the PayrollZA project; keep the two in step by hand. No pension, medical credits or ETI. Callers pass `Decimal(str(float))` (see `payroll_agent/tools.py::_payslip`) to avoid binary-float digits.

## F2 Employee store
does: reads/writes the employee JSON list, appends UTC-stamped audit records, resolves names.
entry: `payroll_agent/store.py::EmployeeStore` (`all`, `save`, `log`, `name_taken`, `find`)
files: `payroll_agent/store.py` (`clean_name`, `check_name` (60 chars max; `NAME_PATTERN` letters incl. Latin-1 accents, space ' . -), `_name_variants`, `append_record`), `payroll_agent/employees.json` (5 fake people; two Siphos on purpose)
flow: `find(name)` -> exact match on name, then possessive-stripped ("thandi's"), then bare trailing s (not when exact) -> partial substring (unique only; several = error listing them) -> else `difflib` suggestions over full names and single words (n=5, cutoff 0.6, top 3) in the error text.
tests: `tests/test_new_tools.py`, `tests/test_tools.py`
gotchas: `find` returns `{"error": ...}` instead of raising; the error text tells the model to ask the user. `exact=True` (rename/remove) skips partial and bare-s matching. Whole-file rewrite on every save; no locking. Only file that touches storage, so a DB swap stays here.

## F3 Internal tool functions
does: 10 plain functions closed over one store + `ToolState`: read `lookup_employee`, `list_employees`, `payroll_summary`, `calculate_payslip`, `explain_payslip`; write `request_payslip_approval`, `update_employee`, `add_employee`, `rename_employee`, `remove_employee`.
entry: `payroll_agent/tools.py::build_toolbox` -> `Toolbox` (`functions` = these, `model_tools` = F4, `state`)
files: `payroll_agent/tools.py` (`ToolState` tracks `last_payslip`, `last_approval`, `last_rows`; `_payslip`, `_whole_age`, `_positive_salary`, `_periods_per_year`), `payroll_agent/schemas.py::PayslipSummary`
consts: `payroll_agent/tools.py::DEFAULT_EMPLOYEES` (package employees.json), `payroll_agent/tools.py::DEFAULT_APPROVED` (`approved_payslips.json`, cwd), `payroll_agent/tools.py::DEFAULT_AUDIT` (`audit_log.json`, cwd), `payroll_agent/tools.py::EDITABLE_FIELDS` (`{"gross_monthly", "age"}`; read only by `update_employee`)
tests: `tests/test_tools.py`, `tests/test_updates.py`, `tests/test_new_tools.py`
gotchas: every tool returns `{"error": ...}` on bad input, never raises (except `ApprovalNeeded`, F10). Payslips are always recalculated from stored data, never taken from model args. The web Team page calls `functions["list_employees"]` and `functions["payroll_summary"]` directly.

## F4 Model-facing tools
does: the only 3 tools the model sees. `employee_pay`: one person or a given salary+age; `fields` subset or full payslip; what-if when name + age/salary (nothing saved); `salary_period` in, `period` out (month/year/week/day); `explain` adds the breakdown. `team_pay`: answer list/count/highest/lowest/total over a figure. `change_employee`: action approve/update/add/rename/remove, dispatches to F3 write functions.
entry: `payroll_agent/tools.py::employee_pay`, `payroll_agent/tools.py::team_pay`, `payroll_agent/tools.py::change_employee`
consts: `payroll_agent/tools.py::READ_ONLY_TOOLS` (employee_pay, team_pay; read by `payroll_agent/agent.py::_tools_for`), `payroll_agent/tools.py::WRITE_TOOLS` (change_employee), `payroll_agent/tools.py::FIGURES` (gross, paye, uif, sdl, net, age; second copy as the `Figure` Literal, keep both in step), `Period` Literal month/year/week/day (keys also in `_periods_per_year`, `PERIOD_PHRASE`, `SALARY_PHRASE`, `PERIOD_LABEL`)
tests: `tests/test_tools.py`, `tests/test_agent.py`
gotchas: docstrings and type hints become the JSON schema (F8), resent every call, so keep docstrings short. Non-month periods divide annual figures by `_periods_per_year` (week 52, day 52*days_per_week); salary_period in is converted inline in `employee_pay` (`* 52 / 12`), a second copy of 52; a daily rate without days_per_week 1-7 returns an error asking the user. `team_pay` highest/lowest with figure "all" uses gross; total of age is refused. `update` needs exactly one non-zero of age/gross_monthly (0 counts as not given).

## F5 Human approval gate
does: each write function validates, builds a before/after summary (with net pay effect), calls `ask_human(summary)`; only on True does it save, log to audit and set `state.last_approval`. Declined = `{"status": "declined"}`, nothing written.
entry: `payroll_agent/tools.py::update_employee`, `payroll_agent/tools.py::add_employee`, `payroll_agent/tools.py::rename_employee`, `payroll_agent/tools.py::remove_employee`, `payroll_agent/tools.py::request_payslip_approval`
files: `ask_human` comes from the caller: `main.py::ask_human` (types y), `web/server.py::Session._ask_human` (pause/replay), `evals/run.py::run_case` (always False)
tests: `tests/test_updates.py`, `tests/test_new_tools.py`, `tests/test_agent.py`, `tests/test_web.py`
gotchas: payslip approvals go to `approved_payslips.json`, other changes to `audit_log.json` (remove keeps the full removed record). A no-op update (same value) errors before asking. The model never sees or decides approval; status comes from `ToolState.last_approval`.

## F6 Agent loop
does: greeting shortcut -> append question to recent history -> up to `MAX_STEPS` model calls; runs each tool call; stops when the model sends no tool calls; final text validated locally; code sets status, payslip and table.
entry: `payroll_agent/agent.py::run_agent`
files: `payroll_agent/agent.py` (`run_tool`, `_tools_for`, `_with_all_totals`, `_remember_conversation`, `remember`, `apply_approved`, `ApprovalNeeded`), `payroll_agent/schemas.py` (`ModelReply`, `AgentResult`), `payroll_agent/llm.py` (`UserMessage`, `ToolCall`, `ModelTurn`, `ToolResults`)
flow: question -> `GREETING`? fixed reply -> `_tools_for` (read-only tools unless `WRITE_INTENT` matches this or the previous user message) -> `llm.step` -> `_with_all_totals` (team total with no figure word -> figure "all") -> `run_tool` -> one call and not `MORE_TO_DO`? code reply (F7) and return -> else loop -> `llm.structure` -> `drop_markdown_tables` if a code table exists -> `tidy_money`
consts: `MAX_STEPS` 6, `MAX_CONVERSATION_MESSAGES` 8 (both: "Where to change X"), `payroll_agent/agent.py::SYSTEM_PROMPT` (~10 rule lines), `payroll_agent/agent.py::WRITE_INTENT` (regex: approv/updat/chang/set/rais/add/hir/renam/typo/fix/remov/delet/fire/left/leav...; read by `_tools_for`), `payroll_agent/agent.py::MORE_TO_DO` ("and/also/plus/then + if/what/how..." or two `?`), `payroll_agent/agent.py::FIGURE_WORDS` (gross/net/take-home/paye/tax/uif/sdl/salary/wage/earn/cost; read by `_with_all_totals`), `payroll_agent/agent.py::GREETING` (hi/hello/hey/howzit/hallo/good morning.../what can you do/who are you/help)
tests: `tests/test_agent.py`, `tests/test_web.py`
gotchas: `run_tool` turns a TypeError from bad args into an error for the model; unknown tool names too. Hiding the write tool is only a token saving; approval is enforced in the tool. "Penny" is kept out of `SYSTEM_PROMPT` on purpose (the eval got worse with it). `change_employee` replies always skip the 2nd model call when `_change_reply` has words, even with `MORE_TO_DO`.

## F7 Code-written replies
does: puts a successful read-only result or an approved/declined change into words without a second model call, from tool args + tool result only. `team_pay` list and `explain` go back to the model.
entry: `payroll_agent/agent.py::_format_reply`, `payroll_agent/agent.py::_change_reply`
files: `payroll_agent/agent.py` (`_employee_reply`, `_full_employee_reply`, `_team_reply`, `_ranking_reply`, `_period_phrase`, `tidy_money`, `drop_markdown_tables`, `_money`, `_join`)
consts: `payroll_agent/agent.py::LABELS` (gross pay, PAYE, UIF, "SDL (paid by the employer)", net pay), `payroll_agent/agent.py::PERIOD_PHRASE` (week = "a week, averaged over 52 weeks"), `payroll_agent/agent.py::SALARY_PHRASE`, `payroll_agent/agent.py::PERIOD_LABEL` (week = "weekly average (52 weeks per year)")
tests: `tests/test_agent.py`, `tests/test_web.py` (`tidy_money` cases)
gotchas: money always as R25,000.00; the format is copied in `_money`, `update_employee`'s summary, `web/server.py::_rands` and `web/static/app.js` `money()`. `tidy_money` rewrites the model's own amounts (spaces, narrow no-break spaces) to that form. Age change crossing 65/75 adds a rebate note (`_change_reply`, hard-coded ages, not read from the engine).

## F8 LLM client
does: wraps the OpenAI-compatible chat API: builds tool schemas from function signatures, converts neutral history to messages, one call per `step`, parses tool calls, sums token usage; `structure` validates the final text with no API call.
entry: `payroll_agent/llm.py::ChatLLM` (`step`, `structure`, `_to_messages`)
files: `payroll_agent/llm.py` (`with_retry`, `_function_schema`)
consts: `payroll_agent/llm.py::DEFAULT_MODEL` (openai/gpt-oss-20b; also read by `main.py` and `evals/run.py`), `payroll_agent/llm.py::DEFAULT_BASE_URL` (https://api.groq.com/openai/v1), `DEFAULT_TIMEOUT_SECONDS`, `RETRY_CODES`, `MAX_ATTEMPTS` (values: "Where to change X"); sampling inline in `ChatLLM.step` (temperature 0.2, top_p 0.7, reasoning_effort low; `tests/test_llm.py` asserts them)
tests: `tests/test_llm.py`, `tests/test_retry.py`, fake model `tests/fake_llm.py`
gotchas: only file that knows the provider. `_function_schema` supports str/int/float/bool/Literal/list[Literal] and raises TypeError on anything else. `structure` marks a reply ending in "?" as needs_clarification. Missing key -> ValueError (web maps it to 503).

## F9 Terminal CLI
does: REPL with Penny; approval by typing y; prints code-built table for team lists; `--stats` prints timestamped model/tool/token logs.
entry: `main.py::main`
files: `main.py` (`ask_human`, `format_table`, `log`, `STATS`)
gotchas: edits `payroll_agent/employees.json` for real (no copy). HTTP 410 from the provider means a wrong model/base URL, not something to retry.

## F10 Web server
does: FastAPI app: one `Session` per browser id (own temp copy of employees, toolbox, LLM client, history, one pending approval, trace). Approval = pause by exception, approve by replay.
entry: `web/server.py::create_app`, module-level `web/server.py::app` for uvicorn
files: `web/server.py` (`Session`, `Pending`, `ChatRequest`, `ApproveRequest`, `Reply`, `TeamReply`, `ActivityReply`, `describe_entry`, `read_activity`, `default_llm_factory`, `_friendly_error`)
flow: `POST /api/chat` -> `run_agent` -> write tool calls `Session._ask_human` -> raises `ApprovalNeeded` (call attached by `run_tool`) -> `Pending` stored, reply status needs_approval + card id -> `POST /api/approve` -> reject: nothing saved; approve: `replay_summary` set -> `apply_approved` reruns the same `ToolCall`, no model call -> approves only if the new summary equals the one shown. `GET /api/team`, `GET /api/activity` read-only, no model. `GET /health`.
consts: `SESSION_TTL_SECONDS` 7200 s, `MAX_SESSIONS` 50 (readers: "Where to change X"), `web/server.py::SESSION_ID_PATTERN` (`^[A-Za-z0-9_-]{8,64}$`), `web/server.py::MAX_TRACE_LINE` (300, longer lines cut + "..."); message 1-500 chars in `ChatRequest` (copy: `maxlength="500"` in index.html), approval_id max 64 in `ApproveRequest`
tests: `tests/test_web.py`
gotchas: a new chat message cancels any open approval. Approval ids compared with `secrets.compare_digest`, single use. Data changed since the card -> summary differs -> "Nothing was changed". OpenAPI/docs routes are off. CSP `default-src 'self'`: no inline script or style anywhere in the page. Single process, in-memory sessions.

## F11 Web page
does: sidebar tabs Chat / Team / Activity; chat panel docks right on wide screens (min-width 1240px) and follows across tabs; approval card with Approve/Reject; payslip box, code-built team table, "How Penny got this" trace; suggestion chips (everyday + safeguards); light/dark theme.
entry: `web/static/index.html` (loads `web/static/app.js` as a module)
files: `web/static/app.js` (`send`, `renderReply`, `approvalCard`, `loadTeam`, `loadActivity`, `selectTab`, `placeChat`, `renderMarkdown`), `web/static/styles.css`, `docs/penny.png` (README screenshot)
consts: `web/static/app.js` (`EVERYDAY` 4 chips, `SAFEGUARDS` tagged chips, `WELCOME`); localStorage keys penny-session and penny-theme; dock breakpoint 1240px in both app.js `matchMedia` and styles.css `@media`
tests: `tests/test_web.py` (page served + headers)
gotchas: model text is only ever inserted with textContent/text nodes, never HTML (keep it that way). Chips name demo people (Thandi Nkosi, Sipho Khumalo) from employees.json: rename them there and the chips break. Team row "Changed" badge comes from the newest Activity entry.

## F12 Live eval
does: runs each case's turns against the real model on a temp copy of the data with approval always declined; grades reply text for required/forbidden strings and invented rand amounts; sums calls and tokens from the timing log line; paces under a tokens-per-minute budget.
entry: `evals/run.py::main`
files: `evals/run.py` (`grade`, `run_case`, `wait_for_budget`), `evals/cases.json` (31 cases), `evals/baseline.json` (results before the redesign)
consts: `evals/run.py::TOKENS_PER_MINUTE` (env `EVAL_TPM`, default 6000), `evals/run.py::TIMING` (regex `timing: (\d+) model calls .*tokens in=(\d+) out=(\d+)`, must match the log line in `payroll_agent/agent.py::run_agent`)
gotchas: costs real tokens; not part of pytest. If you change the `timing:` log text in `run_agent`, token counts here silently read 0. Known misses per README: take-home, earn.

## Repo files that are not code
`README.md` (user guide, results, design decisions, limitations), `.env.example` (env var template, no real key), `.gitignore`, `requirements.txt`, `docs/penny.png`, `scripts/check_feature_map.py` (this map's checker), `AGENTS.md` / `CLAUDE.md` (agent rules).
