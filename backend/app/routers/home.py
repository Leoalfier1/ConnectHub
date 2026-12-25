from fastapi import APIRouter, Query

from app.schemas.home import HomeContentResponse, ServiceTopic, SuggestedQuestion
from app.services.constants import MAX_QUESTION_LENGTH, Language
from app.services.home_content import get_service_topics, get_suggested_questions

router = APIRouter(prefix="/api", tags=["home"])


@router.get("/home-content", response_model=HomeContentResponse)
def get_home_content(lang: Language = Query(default="en")) -> HomeContentResponse:
    return HomeContentResponse(
        suggested_questions=[
            SuggestedQuestion(**question) for question in get_suggested_questions(lang)
        ],
        service_topics=[ServiceTopic(**topic) for topic in get_service_topics()],
        max_question_length=MAX_QUESTION_LENGTH,
    )
