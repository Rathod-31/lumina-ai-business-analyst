"""Offline dependency checks. Run from the repository root with python -m scripts.check_environment."""
import argparse
from importlib import import_module
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--analytics", action="store_true")
    parser.add_argument("--worker", action="store_true")
    parser.add_argument("--full", action="store_true")
    args = parser.parse_args()
    for module in ("fastapi", "sqlalchemy", "sqlglot", "langsmith", "pydantic_settings",
                   "sklearn", "statsmodels", "reportlab", "pptx", "openpyxl"):
        import_module(module)
    from docx import Document
    buf = BytesIO()
    document = Document()
    document.add_paragraph("Lumina")
    document.save(buf)
    buf.seek(0)
    if Document(buf).paragraphs[0].text != "Lumina":
        raise RuntimeError("DOCX round trip failed")
    print("Core imports and DOCX round trip passed")
    if args.worker or args.full:
        import_module("celery")
        import_module("redis")
        print("Worker dependencies available")
    if args.analytics or args.full:
        from prophet import Prophet
        from xgboost import XGBRegressor
        import numpy as np
        import pandas as pd
        x = np.arange(20, dtype=float)
        model = Prophet()
        model.fit(pd.DataFrame({"ds": pd.date_range("2024-01-01", periods=20), "y": x}))
        forecast = model.predict(model.make_future_dataframe(periods=1))
        tree = XGBRegressor(n_estimators=2, n_jobs=1).fit(x[:, None], x)
        if not np.isfinite([forecast.yhat.iloc[-1], tree.predict([[20.0]])[0]]).all():
            raise RuntimeError("Forecast output was not finite")
        print("Prophet and XGBoost fit and predict passed on synthetic data")
    if args.full:
        import chromadb
        from chromadb.config import Settings
        for module in ("sentence_transformers", "ragas", "langchain", "opentelemetry.sdk.trace"):
            import_module(module)
        with TemporaryDirectory() as tmp:
            client = chromadb.PersistentClient(path=str(Path(tmp) / "store"),
                                               settings=Settings(anonymized_telemetry=False))
            collection = client.create_collection("lumina_check", embedding_function=None)
            collection.add(ids=["sample"], embeddings=[[1.0, 0.0]])
            if collection.query(query_embeddings=[[1.0, 0.0]], n_results=1)["ids"] != [["sample"]]:
                raise RuntimeError("Chroma vector lookup failed")
        print("RAG imports and local Chroma lookup passed. Model weights were not tested.")


if __name__ == "__main__":
    main()
