from pydantic import BaseModel


class SuggestedQuestion(BaseModel):
    id: str
    text: str


class ServiceTopic(BaseModel):
    id: str
    title: str


class HomeContentResponse(BaseModel):
    suggested_questions: list[SuggestedQuestion]
    service_topics: list[ServiceTopic]
    max_question_length: int
