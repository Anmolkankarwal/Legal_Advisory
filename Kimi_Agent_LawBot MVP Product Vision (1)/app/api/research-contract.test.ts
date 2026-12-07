import { describe, expect, it } from "vitest";
import { formatResearchResult, ResearchPipelineResultSchema } from "./research-contract";

const base = {
  decision: "INSUFFICIENT" as const,
  answer: "The verified section supports the first part only.",
  requirements: [
    { id: "R1", description: "The applicable provision", mandatory: true, type: "offence element", verified: true },
    { id: "R2", description: "The procedural condition", mandatory: true, type: "procedure", verified: false },
  ],
  evidence: [{ chunkId: "BNS-1-a", act: "BNS", section: "1", quote: "Exact statutory words", sourceUrl: "https://www.indiacode.nic.in/source.pdf" }],
};

describe("research service response contract", () => {
  it("rejects malformed service results before storing assistant content", () => {
    expect(ResearchPipelineResultSchema.safeParse({ ...base, decision: "MAYBE" }).success).toBe(false);
  });

  it("preserves insufficiency, verified evidence, and unresolved mandatory requirements", () => {
    const parsed = ResearchPipelineResultSchema.parse(base);
    const result = formatResearchResult(parsed);
    expect(result.structured.decision).toBe("INSUFFICIENT");
    expect(result.structured.actionableSteps).toEqual(["Not verified: The procedural condition"]);
    expect(result.structured.evidence[0].quote).toBe("Exact statutory words");
    expect(result.content).toContain("not legal advice");
  });

  it("deduplicates repeated Act and section references", () => {
    const result = formatResearchResult(ResearchPipelineResultSchema.parse({
      ...base,
      evidence: [...base.evidence, { ...base.evidence[0], chunkId: "BNS-1-b", quote: "Another exact line" }],
    }));
    expect(result.structured.legalReferences).toHaveLength(1);
  });
});
