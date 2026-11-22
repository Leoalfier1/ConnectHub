import os
from dotenv import load_dotenv
load_dotenv()

# 1. Embedding test
from sentence_transformers import SentenceTransformer
model = SentenceTransformer("BAAI/bge-m3")
emb = model.encode(["Unsa ang requirements sa business permit?"],
                   normalize_embeddings=True)
print("Embedding shape:", emb.shape)   # expect (1, 1024)

# 2. Gemini test
from google import genai
client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
r = client.models.generate_content(
    model="gemini-2.5-flash",   # replace with a current Flash model if this errors
    contents="Say hello in Cebuano in one sentence.",
)
print(r.text)