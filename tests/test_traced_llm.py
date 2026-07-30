"""Test LLM with THREADS + USER tracking."""
import os
import uuid
from dotenv import load_dotenv
load_dotenv()

# Setup LangSmith
os.environ["LANGCHAIN_TRACING_V2"] = "true"
os.environ["LANGCHAIN_API_KEY"] = os.getenv("LANGSMITH_API_KEY", "")
os.environ["LANGCHAIN_PROJECT"] = "ai-business-analyst"

from langsmith import traceable
from langsmith.run_helpers import trace
from llm.manager import LLMManager, build_default_chain


@traceable(
    run_type="llm",
    name="lumina_chat"
)
def chat_with_ai(question: str, user_id: str, session_id: str):
    """Traced chat with user + session context."""
    mgr = LLMManager(clients=build_default_chain())
    result = mgr.generate(question)
    return {
        "question": question,
        "answer": result.text,
        "model": result.model,
        "user_id": user_id,
        "session_id": session_id,
    }


# ═══════════════════════════════════════════════
# Simulate 3 USERS with different SESSIONS
# ═══════════════════════════════════════════════

users = [
    {
        "user_id": "rahul@company.com",
        "user_name": "Rahul Sharma",
        "session_id": f"session_{uuid.uuid4().hex[:8]}",
        "questions": [
            "What is Lumina AI?",
            "Show me North region sales",
            "Compare Q3 vs Q4"
        ]
    },
    {
        "user_id": "priya@company.com",
        "user_name": "Priya Patel",
        "session_id": f"session_{uuid.uuid4().hex[:8]}",
        "questions": [
            "Top 5 products by revenue",
            "Which customers are at risk?"
        ]
    },
    {
        "user_id": "amit@company.com",
        "user_name": "Amit Kumar",
        "session_id": f"session_{uuid.uuid4().hex[:8]}",
        "questions": [
            "Forecast next quarter revenue",
        ]
    }
]

for user in users:
    print(f"\n{'='*60}")
    print(f"USER: {user['user_name']} ({user['user_id']})")
    print(f"SESSION: {user['session_id']}")
    print(f"{'='*60}")
    
    for i, question in enumerate(user['questions'], 1):
        print(f"\n  Q{i}: {question}")
        
        # Use LangSmith with metadata + thread grouping
        with trace(
            name="chat_message",
            run_type="chain",
            project_name="ai-business-analyst",
            tags=[
                f"user:{user['user_id']}",
                f"session:{user['session_id']}",
                f"message:{i}"
            ],
            metadata={
                "user_id": user['user_id'],
                "user_name": user['user_name'],
                "session_id": user['session_id'],
                "message_number": i,
                "conversation_length": len(user['questions'])
            }
        ) as run:
            try:
                result = chat_with_ai(
                    question=question,
                    user_id=user['user_id'],
                    session_id=user['session_id']
                )
                print(f"     A: {result['answer'][:150]}")
                
                # Add outputs to trace
                run.outputs = {"answer": result['answer'][:200]}
                
            except Exception as e:
                print(f"     Error: {e}")

print(f"\n{'='*60}")
print("✅ ALL TRACES SENT TO LANGSMITH!")
print(f"{'='*60}")
print("\nDashboard: https://smith.langchain.com")
print("Project: ai-business-analyst")
print("\nYou can now filter by:")
print("  - user:rahul@company.com")
print("  - session:session_xxxxx")
print("  - message:1, message:2, etc.")

