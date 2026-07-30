"""
Clean up duplicate documents and reset RAG vector store.
Run this ONCE to remove all auto-uploaded synthetic docs.
"""
import sys
import shutil
import sqlite3
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

def clean_vector_store():
    """Delete ChromaDB storage and documents registry."""
    project_root = Path(__file__).resolve().parent.parent
    storage_dir = project_root / "storage"
    
    # Delete ChromaDB directory
    chromadb_dir = storage_dir / "chromadb"
    if chromadb_dir.exists():
        print(f"Deleting ChromaDB directory: {chromadb_dir}")
        shutil.rmtree(chromadb_dir, ignore_errors=True)
        print("  [OK] ChromaDB cleanup attempted")
    
    # Delete documents registry file
    registry = storage_dir / "documents_registry.json"
    if registry.exists():
        print(f"Deleting documents registry: {registry}")
        registry.unlink()
        print("  [OK] Registry deleted")
    
    # Delete vector_index.json if present
    vector_index = storage_dir / "vector_index.json"
    if vector_index.exists():
        print(f"Deleting vector index: {vector_index}")
        vector_index.unlink()
        print("  [OK] Vector index deleted")

    # Delete uploaded files
    docs_dir = storage_dir / "documents"
    if docs_dir.exists():
        for f in docs_dir.iterdir():
            if f.is_file():
                try:
                    f.unlink()
                except Exception:
                    pass
        print(f"  [OK] Deleted stored files in {docs_dir}")
    
    # Clear documents table in SQLite lumina_system.db
    db_path = storage_dir / "lumina_system.db"
    if db_path.exists():
        try:
            with sqlite3.connect(db_path) as conn:
                conn.execute("DELETE FROM documents")
                conn.commit()
                print("  [OK] Deleted document records in SQLite lumina_system.db")
        except Exception as e:
            print(f"  [NOTE] SQLite cleanup note: {e}")
    
    print("\n[OK] RAG store completely cleaned!")

if __name__ == "__main__":
    print("=" * 60)
    print("Lumina RAG Store Cleanup")
    print("=" * 60)
    clean_vector_store()
