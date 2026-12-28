# Find the chat-model calls

Goal: a list of every place the code sends a prompt to a chat model, then a verdict per place:
**decision** or **writing**. Search, then read each hit and follow it to the caller.

## 1. Search

Run these as Grep searches over the repo (skip `node_modules`, `.venv`, `dist`, `build`, vendored
code and tests unless the person asks). One hit is often a shared wrapper (`ask()`, `llm.call()`);
then search for the wrapper's callers: each caller is a spot.

| Stack | Search for |
|---|---|
| OpenAI (Python, TS) | `chat.completions.create`, `responses.create`, `beta.chat.completions.parse`, `from openai`, `"openai"` |
| Azure OpenAI | `AzureOpenAI`, `azure_endpoint`, `openai.azure.com` |
| Anthropic | `messages.create`, `messages.stream`, `@anthropic-ai/sdk`, `import anthropic` |
| Google Gemini | `generate_content`, `generateContent`, `google.genai`, `@google/genai`, `GenerativeModel` |
| AWS Bedrock | `invoke_model`, `converse(`, `InvokeModelCommand`, `ConverseCommand`, `bedrock-runtime` |
| LiteLLM | `litellm.completion`, `acompletion(`, `litellm` in config files |
| LangChain / LangGraph | `ChatOpenAI`, `ChatAnthropic`, `init_chat_model`, `.invoke(`, `with_structured_output`, `bind_tools`, `StateGraph`, `add_conditional_edges` |
| Vercel AI SDK | `generateText`, `generateObject`, `streamText`, `streamObject`, `from "ai"` |
| LlamaIndex | `llm.complete`, `llm.chat`, `as_query_engine`, `RouterQueryEngine`, `LLMSingleSelector` |
| OpenAI Agents SDK | `Agent(`, `Runner.run`, `handoffs=`, `@function_tool` |
| Go | `openai-go`, `Chat.Completions.New`, `Responses.New`, `anthropic-sdk-go`, `Messages.New`, `sashabaranov/go-openai`, `CreateChatCompletion`, `google.golang.org/genai`, `tmc/langchaingo`, `GenerateFromSinglePrompt` |
| Rust | `async_openai`, `.chat().create(`, `rig::providers`, `.prompt(`, `genai::Client`, `exec_chat`, `ollama_rs`, `reqwest` posts to the URLs in the Raw HTTP row |
| MCP clients | `ClientSession`, `list_tools`, `call_tool`, `mcpServers` |
| Raw HTTP | `/v1/chat/completions`, `/v1/messages`, `api.openai.com`, `api.anthropic.com`, `generativelanguage.googleapis.com` |
| Others | `ollama`, `mistralai`, `cohere`, `groq`, `together`, `openrouter` |

Also read config files (`.env.example`, `settings.py`, `config.ts`, YAML) for model names, and code
comments, READMEs, cron and queue settings for how often each path runs. Never read `.env` itself:
it holds keys.

## 2. Decision or writing

Read the prompt, the output handling and the caller. Use the test in
[fit-check.md](../../vakyn-get-started/references/fit-check.md): the answer is one of a known set, the
evidence fits in the request, and a careful reader could decide it.

**Signs of a decision** (any one is enough to look closer):

- Output schema with a fixed set of values: `enum`, `Literal[...]`, `z.enum`, a JSON schema with
  `"enum"`, JSON mode returning one field from a list.
- `tools=` / `tool_choice` / `bind_tools` / `handoffs`: the model picks a tool or agent.
- Prompts like "answer only yes or no", "return one of", "reply with the number only", "rate from
  1 to 5", "which of the following", "APPROVE or REJECT".
- Prompts or schemas that copy values out of a document: "extract the invoice number, total and
  due date", an output schema of names, IDs, amounts and dates read from the input.
- Prompts that guess a quantity the text implies: "estimate how many hours", "how many users are
  affected", "how long until".
- Prompts over many items at once: "rerank these results", "sort by relevance", "which of these
  match", "reconcile the payments with the invoices", "tag each review".
- A chat model that shortens context before another call: "summarize the relevant parts of this
  document", a pre-pass that trims retrieved chunks.
- Small `max_tokens` (1 to 20).
- Code compares the output to fixed strings: `== "yes"`, `startswith`, `in TEAMS`, a `switch` on
  the answer, `int(answer)`.
- Routers: `add_conditional_edges`, `RouterQueryEngine`, a dict of handlers keyed by the answer.

| Kind of decision | VAKYN question type |
|---|---|
| sort, route, categorize, assign | `choice` with an escape option (`other`, `none`) |
| yes/no check, flag, gate, approve/reject | `noul` (one per rule if the prompt lists several) |
| rate, score, grade, urgency, severity | `score` with described levels, lowest first |
| pick a tool or next step | `choice` over tool names plus `none` and `ask_user`; the chat model fills the arguments |
| pick the best match from a short list | `choice` over the candidates plus `none` |
| read a value the text states (a name, an ID, an amount, a date, a duration, every line item) | extract question (`span`, `number`, `integer`, `datetime`, `duration`, `list`), with the text it came from; a whole output schema of such fields → `/v1/extract` |
| guess a quantity the text implies but does not state (hours of work, people affected) | `estimate` with a unit: a value and an 80% range |
| tag with all that apply | one `noul` per tag in one request; many texts with the same labels → `/v1/classify` with `multi_label` (a label under the cut-off is a no; `none_label` is for one label each, never with `multi_label`) |
| sort many texts into one label each | `/v1/classify` (up to 128 texts a call) |
| pair items across two lists (payments to invoices, records to records) | `/v1/match`; `amount` when totals must agree |
| order many items by one instruction (rerank search results, a queue) | `/v1/rank`; `k` for the best few |
| cut a long document down before a chat-model call | `/v1/compress` with the query: the chat call stays, on fewer input tokens |

**Signs of writing** (mark **keep**): the output is shown to a person or stored as text, the
prompt asks to write, reply, summarize, draft, translate, rewrite or explain, `temperature` above
0, larger `max_tokens`, streaming to a UI.

**Mixed calls.** One call can do both, for example a tool loop that picks tools and then writes the
final answer, or a prompt that returns `{"team": ..., "reply": ...}`. List the decision part as a
spot and the writing part as keep, both at the same `file:line`.

## 3. Does not fit

List these with the reason, not as spots:

- **Needs live data**: the answer depends on a database, an API or today's date that is not in
  the prompt. Code fetches it; VAKYN can only judge what is in the state.
- **Output is free text**: writing (keep).
- **Evidence too long**: the state plus the question would pass 32,768 tokens (see
  [api.md](../../vakyn-get-started/references/api.md#limits)), for example a whole week of tickets or a
  long contract. Code must cut it to the relevant part or split it first; `/v1/compress` itself
  enforces the same 32,768-token limit, so it trims documents under that cap before a chat call or
  a multi-question request.
- **More than 255 options**: still fits with a two-step pick; note it as larger effort.
- **Arithmetic, counting, dates, thresholds**: code, not a question.
