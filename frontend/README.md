# Lumina Frontend

## How to Run

### Step 1 — Start the Backend
cd ai-business-analyst
.venv\Scripts\activate
uvicorn api.main:app --host 0.0.0.0 --port 8080 --reload

### Step 2 — Start the Frontend
cd ai-business-analyst\frontend
python -m http.server 3000

### Step 3 — Open in Browser
http://localhost:3000/pages/auth.html

## Important Notes
- Backend must be running on port 8080 before opening the frontend
- Do NOT open HTML files directly (file:// URLs will fail due to CORS)
- Use http://localhost:3000 only
- If you get CORS errors, check that backend allows http://localhost:3000 origin
