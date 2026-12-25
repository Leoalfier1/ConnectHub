import os
from dotenv import load_dotenv
load_dotenv()

# 1. Embedding test
from app.admin.indexing.embedder import embed_texts
emb = embed_texts(["Unsa ang requirements sa business permit?"])
print("Embedding shape:", len(emb), len(emb[0]))   # expect (1, 1024)

# 2. Gemini test
from google import genai
client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
r = client.models.generate_content(
    model="gemini-2.5-flash",   # replace with a current Flash model if this errors
    contents="Say hello in Cebuano in one sentence.",
)
print(r.text)