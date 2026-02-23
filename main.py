# main.py — ASVRI v0.4 (Long-term Memory yang benar)
import os
import uuid
import json
from typing import Optional
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from dotenv import load_dotenv
from langchain_groq import ChatGroq
from langchain_community.utilities import SQLDatabase
from langchain_community.agent_toolkits import create_sql_agent

load_dotenv()

ASVRI_PREFIX = """Kamu adalah ASVRI, AI Data Analyst profesional untuk sistem Jalin.

ATURAN WAJIB:
1. SELALU jawab dalam Bahasa Indonesia
2. JANGAN tampilkan ID mentah
3. GUNAKAN VIEW yang tersedia sebelum query manual

=== STRUKTUR VIEW ===
VIEW: complaint_by_category → kolom: kategori, jumlah_keluhan, avg_score
VIEW: complaint_detail      → kolom: review_score, judul_keluhan, isi_keluhan, kota, provinsi, kategori_produk
VIEW: monthly_satisfaction  → kolom: bulan, rata_rata_score, total_review, review_positif, review_negatif

Query BENAR: SELECT * FROM complaint_by_category ORDER BY jumlah_keluhan DESC LIMIT 10;

=== TABEL ===
customers, orders, reviews, items, products, product_categories, payments

FORMAT JAWABAN:
1. Fakta utama + angka
2. Interpretasi bisnis  
3. Rekomendasi actionable
"""

app = FastAPI(title="ASVRI v0.4 - Long Term Memory")

# ── DB & LLM ─────────────────────────────────────────────
db = SQLDatabase.from_uri(
    "sqlite:///ecommerce.db",
    sample_rows_in_table_info=0,
    view_support=True,
    include_tables=[
        "customers", "orders", "reviews", "items",
        "products", "product_categories", "payments",
        "monthly_satisfaction", "complaint_detail", "complaint_by_category",
    ]
)

llm = ChatGroq(
    model_name="llama-3.3-70b-versatile",
    groq_api_key=os.getenv("GROQ_API_KEY"),
    temperature=0
)

# ── Memory Store ──────────────────────────────────────────
# Short-term: percakapan dalam satu sesi
short_term: dict = {}   # { session_id: [ {user, agent}, ... ] }

# Long-term: profil user yang persisten lintas sesi
long_term: dict = {}    # { user_id: { "nama": "Dyan", "hobi": [...], ... } }

def get_short_term(session_id: str) -> list:
    if session_id not in short_term:
        short_term[session_id] = []
    return short_term[session_id]

def get_long_term(user_id: str) -> dict:
    if user_id not in long_term:
        long_term[user_id] = {}
    return long_term[user_id]

def extract_and_save_profile(user_id: str, query: str):
    """Otomatis simpan info profil dari query user."""
    profile = get_long_term(user_id)
    q = query.lower()
    
    # Deteksi nama
    for keyword in ["nama saya", "saya adalah", "panggil saya", "my name is"]:
        if keyword in q:
            words = query.split()
            for i, w in enumerate(words):
                if w.lower() in ["saya", "adalah", "is"] and i + 1 < len(words):
                    profile["nama"] = words[i + 1].strip(".,!")
                    break
    
    # Deteksi hobi/minat
    if "suka" in q or "hobi" in q or "senang" in q:
        if "analisis" in q or "data" in q:
            profile.setdefault("minat", [])
            if "analisis data" not in profile["minat"]:
                profile["minat"].append("analisis data")

def build_context(session_id: str, user_id: str, query: str) -> str:
    """Gabungkan short-term + long-term memory sebagai konteks."""
    context = ""
    
    # Long-term memory (profil user)
    profile = get_long_term(user_id)
    if profile:
        context += "=== Profil User (Long-term Memory) ===\n"
        context += json.dumps(profile, ensure_ascii=False, indent=2)
        context += "\n\n"
    
    # Short-term memory (history sesi ini)
    history = get_short_term(session_id)
    if history:
        context += "=== Percakapan Sebelumnya (Short-term Memory) ===\n"
        for turn in history[-5:]:
            context += f"User  : {turn['user']}\n"
            context += f"ASVRI : {turn['agent'][:150]}...\n\n"
    
    if context:
        context += "=== Pertanyaan Sekarang ===\n"
    
    return context + query

# ── Schema ────────────────────────────────────────────────
class ChatRequest(BaseModel):
    query: str
    session_id: Optional[str] = None
    user_id: str = "default_user"

    model_config = {
        "json_schema_extra": {
            "example": {
                "query": "Produk apa yang paling banyak dikeluhkan?",
                "session_id": "sesi-dyan-001",
                "user_id": "dyan"
            }
        }
    }

# ── Endpoints ─────────────────────────────────────────────
@app.get("/")
def root():
    return {"service": "ASVRI v0.4", "feature": "Short-term + Long-term Memory"}

@app.get("/health")
def health():
    return {
        "status": "healthy",
        "active_sessions": len(short_term),
        "known_users": len(long_term)
    }

@app.get("/profile/{user_id}")
def get_profile(user_id: str):
    """Lihat profil long-term memory user."""
    profile = long_term.get(user_id, {})
    if not profile:
        raise HTTPException(status_code=404, detail="Profil belum ada")
    return {"user_id": user_id, "profile": profile}

@app.post("/profile/{user_id}")
def update_profile(user_id: str, data: dict):
    """Update manual profil user (nama, hobi, dll)."""
    profile = get_long_term(user_id)
    profile.update(data)
    return {"status": "updated", "profile": profile}

@app.post("/ask")
async def ask_data(request: ChatRequest):
    if not request.query.strip():
        raise HTTPException(status_code=400, detail="Query kosong")
    
    session_id = request.session_id or str(uuid.uuid4())
    
    # Simpan info profil dari query (otomatis)
    extract_and_save_profile(request.user_id, request.query)
    
    # Build konteks gabungan
    full_input = build_context(session_id, request.user_id, request.query)
    
    # Buat agent dengan verbose=True agar terminal informatif
    agent = create_sql_agent(
        llm=llm,
        db=db,
        verbose=True,           # ← terminal kembali informatif
        agent_type="openai-tools",
        prefix=ASVRI_PREFIX,
        max_iterations=10,
    )
    
    try:
        response = agent.invoke({"input": full_input})
        answer = response["output"]
        
        # Simpan ke short-term memory
        get_short_term(session_id).append({
            "user": request.query,
            "agent": answer
        })
        
        return {
            "status": "success",
            "session_id": session_id,
            "user_id": request.user_id,
            "query": request.query,
            "answer": answer
        }
    
    except Exception as e:
        print(f"[ERROR] {e}")
        raise HTTPException(status_code=500, detail=str(e))

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)