from typing import Literal
from pydantic import BaseModel, Field, model_validator

RequirementType = Literal["definition", "offence element", "punishment", "procedure", "condition", "exception", "other"]

class Requirement(BaseModel):
    id: str = Field(min_length=1, max_length=12)
    description: str = Field(min_length=1, max_length=500)
    mandatory: bool
    type: RequirementType

class Extraction(BaseModel):
    requirements: list[Requirement] = Field(min_length=1, max_length=5)

    @model_validator(mode="after")
    def validate_requirements(self):
        identifiers = [requirement.id for requirement in self.requirements]
        if len(set(identifiers)) != len(identifiers):
            raise ValueError("requirement identifiers must be unique")
        if not any(requirement.mandatory for requirement in self.requirements):
            raise ValueError("at least one mandatory requirement is required")
        return self

class Coverage(BaseModel):
    requirement_id: str
    status: Literal["supported", "partial", "unsupported"]
    chunk_id: str | None = None
    quote: str = ""
    support_statement: str = ""

class CoverageEnvelope(BaseModel):
    coverage: list[Coverage]

class Chunk(BaseModel):
    chunk_id: str
    provision_id: str
    act: Literal["BNS", "BNSS"]
    section: str
    subsection: str = ""
    source_url: str
    source_date: str
    text: str

class Evidence(BaseModel):
    chunkId: str
    act: str
    section: str
    quote: str
    sourceUrl: str

class AnswerResponse(BaseModel):
    decision: Literal["SUFFICIENT", "INSUFFICIENT"]
    answer: str
    requirements: list[dict]
    evidence: list[Evidence]
    metrics: dict = Field(default_factory=dict)
