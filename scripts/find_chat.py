import shutil, os

base = r"C:\Users\VIJAY\Desktop\Imartius\ai\agentic-ai\ai-business-analyst"

# The file you already saved (wherever it is now)
# Find it first
for root, dirs, files in os.walk(base):
    # Skip venv
    if '.venv' in root:
        continue
    for f in files:
        if f == 'chat.html':
            print("FOUND:", os.path.join(root, f))

            