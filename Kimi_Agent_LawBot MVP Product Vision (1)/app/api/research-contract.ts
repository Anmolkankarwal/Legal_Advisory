import { z } from "zod";

export const ResearchPipelineResultSchema = z.object({
  decision: z.enum(["SUFFICIENT", "INSUFFICIENT"]),
  answer: z.string(),
  requirements: z.array(z.object({
    id: z.string(), description: z.string(), mandatory: z.boolean(), type: z.string(),
    status: z.string().optional(), verified: z.boolean().optional(),
  })),
  evidence: z.array(z.object({
    chunkId: z.string(), act: z.string(), section: z.string(), quote: z.string(), sourceUrl: z.string().optional(),
  })),
  metrics: z.record(z.string(), z.unknown()).optional(),
});

export type ResearchPipelineResult = z.infer<typeof ResearchPipelineResultSchema>;
const disclaimer = "This is educational information, not legal advice. It is limited to the official English texts of the BNS and BNSS.";

export function formatResearchResult(data: ResearchPipelineResult) {
  const legalReferences = [...new Map(data.evidence.map((item) => [
    `${item.act} § ${item.section}`,
    { name: item.act, section: `Section ${item.section}`, description: `Verified evidence: “${item.quote}”` },
  ])).values()];
  const unresolved = data.requirements.filter((r) => r.mandatory && !r.verified);
  const structured = {
    understanding: data.decision === "SUFFICIENT" ? "All mandatory evidence requirements were verified." : "The available statutory evidence is incomplete, so this response is limited.",
    explanation: data.answer,
    actionableSteps: unresolved.length ? [`Not verified: ${unresolved.map((r) => r.description).join("; ")}`] : [],
    legalReferences, disclaimer, decision: data.decision,
    requirements: data.requirements, evidence: data.evidence, metrics: data.metrics ?? {},
  };
  return { content: `${data.answer}\n\n${disclaimer}`, structured };
}
