from pydantic import BaseModel


class SuggestedQuestion(BaseModel):
    id: str
    text: str


class HomeContentResponse(BaseModel):
    suggested_questions: list[SuggestedQuestion]
    max_question_length: int
