import { z } from "zod";
import { createRouter, publicQuery } from "./middleware";
import { getDb } from "./queries/connection";
import { messages, conversations } from "@db/schema";
import { eq } from "drizzle-orm";
import { TRPCError } from "@trpc/server";
import { ResearchPipelineResultSchema, formatResearchResult } from "./research-contract";

async function runResearchPipeline(question: string) {
  const endpoint = (process.env.RAG_SERVICE_URL || "http://127.0.0.1:8765").replace(/\/$/, "");
  let response: Response;
  try {
    response = await fetch(`${endpoint}/v1/answer`, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ question }),
      signal: AbortSignal.timeout(600_000),
    });
  } catch {
    throw new TRPCError({ code: "SERVICE_UNAVAILABLE", message: "The research pipeline is not ready. Start the Python RAG service and load the BNS/BNSS corpus." });
  }
  if (!response.ok) {
    throw new TRPCError({ code: "SERVICE_UNAVAILABLE", message: "The research pipeline could not complete this request. Check the RAG service and model status." });
  }
  const parsed = ResearchPipelineResultSchema.safeParse(await response.json());
  if (!parsed.success) throw new TRPCError({ code: "INTERNAL_SERVER_ERROR", message: "The RAG service returned an invalid response." });
  return formatResearchResult(parsed.data);
}

export const chatRouter = createRouter({
  sendMessage: publicQuery
    .input(z.object({ conversationId: z.number(), content: z.string().min(1).max(4000) }))
    .mutation(async ({ input }) => {
      const db = getDb();
      // Do not persist a question until the evidence-gated research pipeline returns.
      const { content, structured } = await runResearchPipeline(input.content);
      await db.insert(messages).values({ conversationId: input.conversationId, role: "user", content: input.content });
      const result = await db.insert(messages).values({
        conversationId: input.conversationId, role: "assistant", content,
        structuredContent: JSON.stringify(structured),
      });
      const messageId = Number(result[0].insertId);
      const aiMessage = await db.query.messages.findFirst({ where: eq(messages.id, messageId) });
      await db.update(conversations).set({ updatedAt: new Date() }).where(eq(conversations.id, input.conversationId));
      return aiMessage;
    }),
  getMessages: publicQuery
    .input(z.object({ conversationId: z.number() }))
    .query(async ({ input }) => {
      const db = getDb();
      return db.select().from(messages).where(eq(messages.conversationId, input.conversationId)).orderBy(messages.createdAt);
    }),
});
