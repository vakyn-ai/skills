// First call over plain HTTP with the built-in fetch (Node 18+, Bun, Deno); nothing to install.
// Needs VAKYN_API_KEY (vk_...). VAKYN_BASE_URL is optional (default https://api.vakyn.com); VAKYN_MODEL is
// optional (left out, vakyn-latest answers).
export {}; // a module, so top-level await works
const BASE_URL = process.env.VAKYN_BASE_URL ?? "https://api.vakyn.com";
const MODEL = process.env.VAKYN_MODEL;

const response = await fetch(`${BASE_URL}/v1/systemone`, {
  method: "POST",
  headers: { Authorization: `Bearer ${process.env.VAKYN_API_KEY}`, "Content-Type": "application/json" },
  body: JSON.stringify({
    ...(MODEL ? { model: MODEL } : {}),
    state: {
      channel: "email",
      customer: { plan: "team", seats: 12 },
      message: "Since this morning nobody on our team can sign in. We have a client demo at 3pm.",
    },
    questions: {
      outage: {
        type: "noul",
        instructions: "Does the customer's message say they cannot use the product right now?",
      },
      team: {
        type: "choice",
        instructions: "Which team should handle the customer's message?",
        criteria: {
          billing: "Invoices, charges and refunds",
          access: "Sign-in, passwords and permissions",
          product: "Bugs and how-to questions",
          other: "A topic outside billing, sign-in and the product, such as sales or partnerships",
        },
      },
      urgency: {
        type: "score",
        instructions: "How soon does the customer's message need a reply?",
        criteria: ["Can wait a few days", "Today", "Within the hour"],
      },
      demo_time: {
        type: "span",
        instructions: "The time of the customer's client demo",
      },
      people_affected: {
        type: "estimate",
        unit: "count",
        min: 0,
        max: 1000,
        instructions: "How many people on the customer's team cannot sign in?",
      },
    },
  }),
});
if (!response.ok) throw new Error(`VAKYN ${response.status}: ${await response.text()}`);
const { answers } = await response.json();

console.log("outage :", answers.outage.noul);
console.log("team   :", answers.team.choice, answers.team.confidence);
console.log("urgency:", answers.urgency.score);
const demo = answers.demo_time; // extract: the value and the text it was read from
console.log("demo   :", demo.value, demo.confidence, "cited:", demo.citation?.text);
const people = answers.people_affected; // estimate: the middle value and the 80% range
console.log("people :", people.value, `(80% range ${people.low} to ${people.high} ${people.unit})`);
console.log("request:", response.headers.get("x-vakyn-request-id"));
