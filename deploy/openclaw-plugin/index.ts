// Hands every message in the FPL Agent WhatsApp group to the local notifier and sends its answer back.
// No model runs here. The group id is read from ~/.config/fplagent.env (FPLAGENT_WA_TO).
// Messages anywhere else are left alone, and so is anything the notifier has no answer for.
import { readFileSync } from "node:fs";
import { homedir } from "node:os";
import { definePluginEntry } from "openclaw/plugin-sdk/plugin-entry";

const URL = "http://127.0.0.1:8766/ask";

function groupId(): string | undefined {
  try {
    const env = readFileSync(`${homedir()}/.config/fplagent.env`, "utf8");
    return env.match(/^FPLAGENT_WA_TO=(.+@g\.us)\s*$/m)?.[1];
  } catch {
    return undefined;
  }
}

export default definePluginEntry({
  id: "fpl-chat",
  name: "FPL Agent chat",
  description: "Answer done, skip, plan and why in the FPL Agent group from the local notifier.",
  register(api) {
    api.on("before_dispatch", async (event, ctx) => {
      const group = groupId();
      // for a group the session key carries the group id; conversationId is the sender
      const where = `${event?.sessionKey ?? ""} ${ctx?.sessionKey ?? ""}`;
      if (!group || !event?.isGroup || !where.includes(group)) return;
      try {
        const res = await fetch(URL, {
          method: "POST",
          headers: { "content-type": "application/json" },
          body: JSON.stringify({ text: event.content ?? event.body ?? "" }),
          signal: AbortSignal.timeout(150_000),
        });
        const out = (await res.json()) as { text?: string | null };
        return out.text ? { handled: true, text: out.text } : { handled: true };
      } catch {
        return { handled: true, text: "FPL Agent isn't answering right now. Nothing was changed." };
      }
    });
  },
});
