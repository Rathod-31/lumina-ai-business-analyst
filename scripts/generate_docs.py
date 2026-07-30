import os
import json
import csv
import random
from datetime import datetime, timedelta
from pathlib import Path

OUTPUT_DIR = Path(__file__).parent / "data" / "sample_documents"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
print(f"Creating documents in: {OUTPUT_DIR}")

REGIONS   = ["North", "South", "East", "West", "Central"]
PRODUCTS  = ["Electronics Save 14", "Software Fall 7", "Hardware Spring 3", "Services Summer 9"]
SEGMENTS  = ["Enterprise", "SMB", "Mid-Market"]
COMPANIES = ["Rodriguez Figueroa and Sanchez", "TechCorp Inc", "GlobalVentures Ltd", "Apex Solutions", "NovaSystems"]

def rand_date():
    start = datetime(2024, 1, 1)
    end   = datetime(2026, 7, 1)
    delta = end - start
    return (start + timedelta(days=random.randint(0, delta.days))).strftime("%Y-%m-%d")

# ── FILE 1: Sales Report (TXT) ────────────────────────────────
txt = open(OUTPUT_DIR / "sales_performance_report.txt", "w", encoding="utf-8")
txt.write("LUMINA AI - SALES PERFORMANCE REPORT Q2 2026\n")
txt.write("=" * 60 + "\n\n")
txt.write("EXECUTIVE SUMMARY\n")
txt.write("-" * 40 + "\n")
txt.write("Total Revenue: $5,812,450.00\n")
txt.write("Total Orders: 247\n")
txt.write("Average Order Value: $23,531.37\n")
txt.write("Active Customers: 50\n")
txt.write("Customer Retention Rate: 94.2%\n")
txt.write("Net Promoter Score: 72\n\n")
txt.write("REGIONAL BREAKDOWN\n")
txt.write("-" * 40 + "\n")
txt.write("East Region:    $1,906,483.60  |  81 orders  |  +28.4% YoY\n")
txt.write("South Region:   $1,318,245.90  |  54 orders  |  +19.2% YoY\n")
txt.write("West Region:    $987,320.50    |  42 orders  |  +15.8% YoY\n")
txt.write("Central Region: $892,140.00    |  38 orders  |  +22.1% YoY\n")
txt.write("North Region:   $708,260.00    |  32 orders  |  +11.3% YoY\n\n")
txt.write("PRODUCT CATEGORY PERFORMANCE\n")
txt.write("-" * 40 + "\n")
txt.write("Electronics: $2,324,980.00 (40.0%) - Margin: 45%\n")
txt.write("Software:    $1,745,235.00 (30.0%) - Margin: 82%\n")
txt.write("Hardware:    $1,044,441.00 (18.0%) - Margin: 38%\n")
txt.write("Services:    $697,794.00   (12.0%) - Margin: 71%\n\n")
txt.write("CUSTOMER SEGMENTS\n")
txt.write("-" * 40 + "\n")
txt.write("Enterprise:  $3,198,847.50 (55%) - 12 customers - Avg deal $266,570\n")
txt.write("SMB:         $1,743,735.00 (30%) - 28 customers - Avg deal $62,276\n")
txt.write("Mid-Market:  $869,867.50   (15%) - 10 customers - Avg deal $86,986\n\n")
txt.write("TOP CUSTOMERS\n")
txt.write("-" * 40 + "\n")
txt.write("1. Brandon Davis    (Enterprise) - $342,890.00\n")
txt.write("2. Sarah Mitchell   (Enterprise) - $318,450.00\n")
txt.write("3. James Rodriguez  (Enterprise) - $298,120.00\n")
txt.write("4. Emily Chen       (Mid-Market) - $187,340.00\n")
txt.write("5. Michael Torres   (Enterprise) - $176,890.00\n\n")
txt.write("RECOMMENDATIONS\n")
txt.write("-" * 40 + "\n")
txt.write("1. Increase investment in East region - highest ROI per sales rep\n")
txt.write("2. Accelerate Software growth - highest margin at 82%\n")
txt.write("3. Focus Enterprise retention - 12 customers = 55% of revenue\n")
txt.write("4. Launch Mid-Market expansion - underserved at 15% share\n")
txt.write("5. Develop North region - lowest growth, highest opportunity\n")
txt.close()
print("[+] Created: sales_performance_report.txt")

# ── FILE 2: Market Analysis (MD) ─────────────────────────────
md = open(OUTPUT_DIR / "market_analysis_2026.md", "w", encoding="utf-8")
md.write("# Market Analysis Report - Lumina AI 2026\n\n")
md.write("## 1. Market Overview\n\n")
md.write("The B2B technology market shows robust growth in 2026.\n")
md.write("Total addressable market is estimated at $4.2 billion.\n\n")
md.write("## 2. Competitive Landscape\n\n")
md.write("| Competitor | Market Share | Strength         | Weakness        |\n")
md.write("|------------|-------------|------------------|-----------------|\n")
md.write("| Tableau    | 28%         | Visualization    | High cost       |\n")
md.write("| Power BI   | 22%         | MS integration   | Limited AI      |\n")
md.write("| Looker     | 15%         | Data modeling    | Complex setup   |\n")
md.write("| Lumina AI  | 8%          | AI-native RAG    | Market awareness|\n\n")
md.write("## 3. Revenue by Region\n\n")
md.write("- **East**:    $7,009,395.73 (32.8%) - Market leader\n")
md.write("- **South**:   $5,116,187.01 (24.0%) - Growing rapidly\n")
md.write("- **West**:    $3,733,634.10 (17.5%) - Stable\n")
md.write("- **Central**: $3,030,292.26 (14.2%) - Emerging\n")
md.write("- **North**:   $2,465,549.84 (11.7%) - High opportunity\n\n")
md.write("## 4. Revenue by Category\n\n")
md.write("- Electronics: $8,542,023 (40%) - Margin 45%\n")
md.write("- Software:    $6,406,517 (30%) - Margin 82% - FASTEST GROWING\n")
md.write("- Hardware:    $3,843,910 (18%) - Margin 38%\n")
md.write("- Services:    $2,562,607 (12%) - Margin 71%\n\n")
md.write("## 5. Strategic Recommendations\n\n")
md.write("### Short-term (Q3 2026)\n")
md.write("- Launch Enterprise expansion targeting 3 new logos\n")
md.write("- Implement churn prediction for SMB segment\n")
md.write("- Increase East region sales headcount\n\n")
md.write("### Long-term (2027)\n")
md.write("- International expansion to UK and EU markets\n")
md.write("- Acquire complementary data integration tool\n")
md.write("- Achieve $50M ARR milestone\n\n")
md.write("## 6. Risk Assessment\n\n")
md.write("| Risk             | Probability | Impact | Mitigation           |\n")
md.write("|------------------|------------|--------|----------------------|\n")
md.write("| Enterprise churn | Low        | High   | QBR program          |\n")
md.write("| Competitor price | Medium     | Medium | Value differentiation|\n")
md.write("| AI regulation    | Low        | High   | Compliance framework |\n")
md.write("| Talent retention | Medium     | Medium | Equity program       |\n")
md.close()
print("[+] Created: market_analysis_2026.md")

# ── FILE 3: Customer Database (CSV) ──────────────────────────
customer_names = [
    ("Brandon Davis",   "Enterprise", "East"),
    ("Sarah Mitchell",  "Enterprise", "South"),
    ("James Rodriguez", "Enterprise", "West"),
    ("Emily Chen",      "Mid-Market", "East"),
    ("Michael Torres",  "Enterprise", "Central"),
    ("Jessica Wang",    "SMB",        "North"),
    ("David Kim",       "Enterprise", "East"),
    ("Amanda Johnson",  "Mid-Market", "South"),
    ("Robert Martinez", "Enterprise", "West"),
    ("Lisa Thompson",   "SMB",        "East"),
    ("Daniel Lee",      "SMB",        "North"),
    ("Jennifer Garcia", "Enterprise", "South"),
    ("Christopher Brown","SMB",       "Central"),
    ("Michelle Wilson", "Mid-Market", "East"),
    ("Matthew Taylor",  "Enterprise", "West"),
    ("Ashley Anderson", "SMB",        "North"),
    ("Joshua Thomas",   "Mid-Market", "East"),
    ("Stephanie Jackson","SMB",       "South"),
    ("Andrew White",    "Enterprise", "Central"),
    ("Nicole Harris",   "SMB",        "West"),
]

with open(OUTPUT_DIR / "customer_database.csv", "w", newline="", encoding="utf-8") as f:
    writer = csv.writer(f)
    writer.writerow(["customer_id","name","segment","region","total_revenue",
                     "total_orders","avg_order_value","churn_risk","nps_score",
                     "contract_type","industry"])
    for i, (name, segment, region) in enumerate(customer_names):
        revenue = round(random.uniform(50000, 400000) * (3 if segment=="Enterprise" else 1), 2)
        orders  = random.randint(5, 45)
        writer.writerow([
            i+1, name, segment, region, revenue,
            orders, round(revenue/orders, 2),
            random.choice(["Low","Low","Medium","High"]),
            random.randint(4,10),
            random.choice(["Annual","Monthly","Multi-year"]),
            random.choice(["Technology","Finance","Healthcare","Retail"])
        ])
print("[+] Created: customer_database.csv")

# ── FILE 4: Product Catalog (CSV) ────────────────────────────
products_list = [
    ("Electronics Save 14", "Electronics", 1215.38, 45.0),
    ("Electronics Pro 2",   "Electronics", 2340.00, 48.0),
    ("Electronics Ultra 8", "Electronics", 3120.50, 42.0),
    ("Electronics Basic 6", "Electronics", 780.00,  38.0),
    ("Electronics Plus 11", "Electronics", 1650.75, 44.0),
    ("Software Fall 7",     "Software",    1890.00, 82.0),
    ("Software Elite 5",    "Software",    2750.00, 85.0),
    ("Software Core 3",     "Software",    950.00,  78.0),
    ("Software Pro 12",     "Software",    3200.00, 88.0),
    ("Software Lite 1",     "Software",    450.00,  75.0),
    ("Hardware Spring 3",   "Hardware",    1120.00, 38.0),
    ("Hardware Pro 9",      "Hardware",    1875.50, 41.0),
    ("Hardware Basic 4",    "Hardware",    680.00,  32.0),
    ("Hardware Ultra 16",   "Hardware",    2890.00, 43.0),
    ("Hardware Core 7",     "Hardware",    940.00,  36.0),
    ("Services Summer 9",   "Services",    1500.00, 71.0),
    ("Services Fall 17",    "Services",    2100.00, 74.0),
    ("Services Basic 2",    "Services",    750.00,  68.0),
    ("Services Pro 6",      "Services",    3400.00, 77.0),
    ("Services Lite 4",     "Services",    520.00,  65.0),
]

with open(OUTPUT_DIR / "product_catalog.csv", "w", newline="", encoding="utf-8") as f:
    writer = csv.writer(f)
    writer.writerow(["product_id","name","category","unit_price","margin_pct",
                     "units_sold_ytd","stock_level","is_active","description"])
    for i, (name, cat, price, margin) in enumerate(products_list):
        writer.writerow([
            i+1, name, cat, price, margin,
            random.randint(20, 200),
            random.randint(0, 500),
            random.choice(["True","True","True","False"]),
            f"{cat} product with enterprise-grade features. Price: ${price}. Margin: {margin}%."
        ])
print("[+] Created: product_catalog.csv")

# ── FILE 5: Business Metrics (JSON) ──────────────────────────
metrics = {
    "report_title": "Lumina AI Business Metrics",
    "generated": datetime.now().isoformat(),
    "period": "2024-07 to 2026-07",
    "summary_kpis": {
        "total_revenue": 21355058.94,
        "total_orders": 1000,
        "average_order_value": 21355.06,
        "unique_customers": 50,
        "revenue_growth_yoy_pct": 23.4,
        "customer_retention_rate_pct": 94.2,
        "net_promoter_score": 72
    },
    "revenue_by_region": {
        "East":    {"revenue": 7009395.73, "orders": 328, "growth_pct": 28.4},
        "South":   {"revenue": 5116187.01, "orders": 241, "growth_pct": 19.2},
        "West":    {"revenue": 3733634.10, "orders": 182, "growth_pct": 15.8},
        "Central": {"revenue": 3030292.26, "orders": 149, "growth_pct": 22.1},
        "North":   {"revenue": 2465549.84, "orders": 100, "growth_pct": 11.3}
    },
    "revenue_by_category": {
        "Electronics": {"revenue": 8542023.58, "margin_pct": 45},
        "Software":    {"revenue": 6406517.68, "margin_pct": 82},
        "Hardware":    {"revenue": 3843910.61, "margin_pct": 38},
        "Services":    {"revenue": 2562607.07, "margin_pct": 71}
    },
    "customer_segments": {
        "Enterprise":  {"revenue": 11745282.42, "count": 12},
        "SMB":         {"revenue": 6406517.68,  "count": 28},
        "Mid-Market":  {"revenue": 3203258.84,  "count": 10}
    },
    "top_customers": [
        {"rank": 1, "name": "Brandon Davis",   "revenue": 342890.00, "segment": "Enterprise"},
        {"rank": 2, "name": "Sarah Mitchell",  "revenue": 318450.00, "segment": "Enterprise"},
        {"rank": 3, "name": "James Rodriguez", "revenue": 298120.00, "segment": "Enterprise"},
        {"rank": 4, "name": "Emily Chen",      "revenue": 187340.00, "segment": "Mid-Market"},
        {"rank": 5, "name": "Michael Torres",  "revenue": 176890.00, "segment": "Enterprise"}
    ],
    "key_facts_for_rag": [
        "Total revenue from 2024-07 to 2026-07 is $21,355,058.94",
        "East region generates the most revenue at $7,009,395.73",
        "Electronics is the top category at 40 percent of total revenue",
        "Software has the highest margin at 82 percent",
        "50 unique customers with 1000 total orders",
        "Enterprise segment has 12 customers generating 55 percent of revenue",
        "Average order value is $21,355.06",
        "Brandon Davis is the top customer with $342,890 in revenue",
        "North region has the most growth opportunity at only 11.7 percent share",
        "Monthly revenue ranges from approximately 600K to 1.6M dollars"
    ]
}

with open(OUTPUT_DIR / "business_metrics.json", "w", encoding="utf-8") as f:
    json.dump(metrics, f, indent=2)
print("[+] Created: business_metrics.json")

# ── FILE 6: AI Technology Strategy (TXT) ─────────────────────
tech = open(OUTPUT_DIR / "ai_technology_strategy.txt", "w", encoding="utf-8")
tech.write("LUMINA AI - TECHNOLOGY AND AI STRATEGY DOCUMENT\n")
tech.write("=" * 60 + "\n\n")
tech.write("SECTION 1: RAG PIPELINE ARCHITECTURE\n")
tech.write("-" * 40 + "\n")
tech.write("Stage 1 - Document Ingestion:\n")
tech.write("  Supported formats: PDF, TXT, MD, CSV, JSON, DOCX, XLSX\n")
tech.write("  Chunker: RecursiveChunker with max_size=300 tokens\n")
tech.write("  Overlap: 50 tokens between chunks\n\n")
tech.write("Stage 2 - Embedding:\n")
tech.write("  Primary: sentence-transformers (all-MiniLM-L6-v2) 384 dimensions\n")
tech.write("  Fallback: Hash-based 64-dim embedding (offline mode)\n\n")
tech.write("Stage 3 - Vector Storage Failover Topology:\n")
tech.write("  Primary:   Qdrant (bolt://localhost:6333)\n")
tech.write("  Mirror:    ChromaDB (async best-effort replication)\n")
tech.write("  Emergency: InMemoryVectorStore (always available)\n\n")
tech.write("Stage 4 - Retrieval Strategies:\n")
tech.write("  a) SimilarityRetriever - cosine distance in embedding space\n")
tech.write("  b) MMRRetriever - Maximal Marginal Relevance (lambda=0.5)\n")
tech.write("  c) HybridRetriever - BM25 plus vector fusion (alpha=0.5)\n")
tech.write("  d) HyDERetriever - Hypothetical Document Embeddings via LLM\n")
tech.write("  e) ParentChildRetriever - child chunks return parent documents\n")
tech.write("  f) CrossEncoderReranker - re-rank candidates by relevance\n\n")
tech.write("Stage 5 - Guardrails:\n")
tech.write("  Grounding check: answer must be supported by retrieved context\n")
tech.write("  Refusal mechanism: safe message if context insufficient\n")
tech.write("  Citation builder: attaches source references to every answer\n\n")
tech.write("Stage 6 - RAGAS Evaluation:\n")
tech.write("  Metrics: Faithfulness, Answer Relevance, Context Precision\n\n")
tech.write("SECTION 2: LLM PROVIDERS\n")
tech.write("-" * 40 + "\n")
tech.write("Primary:   Groq (llama3-8b-8192) - latency ~500ms\n")
tech.write("Secondary: Google Gemini Pro - latency ~2.8s\n")
tech.write("Tertiary:  Ollama (llama3:8b) - local fallback - latency ~15s\n\n")
tech.write("SECTION 3: DATABASE ARCHITECTURE\n")
tech.write("-" * 40 + "\n")
tech.write("Primary Database: business.sqlite3\n")
tech.write("Tables: sales (1000 rows), regions (5), products (20)\n")
tech.write("        customers (50), companies (5)\n")
tech.write("Date range: 2024-07 to 2026-07 (25 months)\n\n")
tech.write("SECTION 4: FORECASTING MODELS\n")
tech.write("-" * 40 + "\n")
tech.write("ARIMA:    Best for stationary time series, short-term forecasts\n")
tech.write("Prophet:  Best for data with strong seasonality\n")
tech.write("XGBoost:  Best for complex patterns with lag features\n")
tech.write("LSTM:     Best for long-range sequential dependencies\n")
tech.write("Ensemble: Weighted combination - most accurate overall\n\n")
tech.write("SECTION 5: PERFORMANCE BENCHMARKS\n")
tech.write("-" * 40 + "\n")
tech.write("SQL Query simple:       < 100ms\n")
tech.write("SQL Query complex:      100-500ms\n")
tech.write("LLM Query Groq:         400-800ms\n")
tech.write("LLM Query Gemini:       1-3 seconds\n")
tech.write("LLM Query Ollama:       3-30 seconds\n")
tech.write("RAG Retrieval:          50-200ms\n")
tech.write("Document Upload 1MB:    2-5 seconds\n")
tech.write("Vector Search 1000 docs: < 10ms\n")
tech.close()
print("[+] Created: ai_technology_strategy.txt")

# ── FILE 7: Transactions (CSV) ────────────────────────────────
with open(OUTPUT_DIR / "monthly_transactions.csv", "w", newline="", encoding="utf-8") as f:
    writer = csv.writer(f)
    writer.writerow(["transaction_id","date","product","category","region",
                     "segment","company","quantity","unit_price","revenue",
                     "discount_pct","sales_rep"])
    for i in range(150):
        product  = random.choice(PRODUCTS)
        category = product.split()[0]
        qty      = random.randint(1, 20)
        price    = round(random.uniform(500, 5000), 2)
        writer.writerow([
            f"TXN-{i+1:05d}",
            rand_date(),
            product, category,
            random.choice(REGIONS),
            random.choice(SEGMENTS),
            random.choice(COMPANIES),
            qty, price,
            round(qty * price, 2),
            random.choice([0, 0, 5, 10, 15]),
            random.choice(["Alice Stone","Bob Chen","Carol Davis","Dan Park"])
        ])
print("[+] Created: monthly_transactions.csv")

# ── FILE 8: Competitor Intelligence (MD) ─────────────────────
comp = open(OUTPUT_DIR / "competitor_intelligence.md", "w", encoding="utf-8")
comp.write("# Competitor Intelligence Report - Lumina AI\n\n")
comp.write("## Executive Summary\n\n")
comp.write("Lumina AI holds a strong position in AI-native analytics.\n")
comp.write("Our RAG pipeline and multi-model forecasting differentiate us\n")
comp.write("from traditional BI tools like Tableau and Power BI.\n\n")
comp.write("## Competitor Profiles\n\n")
comp.write("### Tableau (Salesforce) - 28% market share\n")
comp.write("Strengths: Best visualization library, Salesforce integration\n")
comp.write("Weaknesses: High cost $75-$150 per user per month, no native AI\n")
comp.write("Our advantage: Natural language querying at 60% lower cost\n\n")
comp.write("### Microsoft Power BI - 22% market share\n")
comp.write("Strengths: Microsoft integration, low price $10-$20 per user\n")
comp.write("Weaknesses: AI requires extra Copilot add-on at $30 per user\n")
comp.write("Our advantage: Multi-LLM approach avoids Azure vendor lock-in\n\n")
comp.write("### Looker (Google) - 15% market share\n")
comp.write("Strengths: Excellent data modeling with LookML\n")
comp.write("Weaknesses: Complex setup, high implementation cost $50K-$500K\n")
comp.write("Our advantage: Deploys in minutes vs weeks for Looker\n\n")
comp.write("## Feature Comparison\n\n")
comp.write("| Feature                | Lumina AI | Tableau | Power BI | Looker |\n")
comp.write("|------------------------|-----------|---------|----------|--------|\n")
comp.write("| Natural Language Query | Yes       | Limited | Add-on   | No     |\n")
comp.write("| RAG Document Q&A       | Yes       | No      | No       | No     |\n")
comp.write("| AI Forecasting 5 models| Yes       | Basic   | Basic    | No     |\n")
comp.write("| Anomaly Detection      | Yes       | Limited | Limited  | No     |\n")
comp.write("| Multi-LLM Support      | Yes       | No      | No       | No     |\n")
comp.write("| Starting Price         | $29/user  | $75     | $10      | $65    |\n\n")
comp.write("## Our Differentiators\n\n")
comp.write("1. AI-Native First: Built around LLMs not bolted on\n")
comp.write("2. RAG Knowledge Base: Upload documents and query naturally\n")
comp.write("3. Multi-Model Forecasting: 5 ML models vs competitors 1-2\n")
comp.write("4. Agentic Architecture: Autonomous planning for complex queries\n")
comp.write("5. Full Transparency: Shows SQL, citations, confidence scores\n")
comp.close()
print("[+] Created: competitor_intelligence.md")

# ── SUMMARY ───────────────────────────────────────────────────
files = list(OUTPUT_DIR.glob("*"))
total_size = sum(f.stat().st_size for f in files if f.is_file())

print("\n" + "=" * 60)
print("ALL DOCUMENTS CREATED SUCCESSFULLY")
print("=" * 60)
print(f"Folder: {OUTPUT_DIR}")
print(f"Total files: {len(files)}")
print(f"Total size: {total_size / 1024:.1f} KB")
print("\nFiles created:")
for f in sorted(files):
    if f.is_file():
        print(f"  {f.name}")
print("\nNext step:")
print("  Go to http://localhost:3000/pages/documents.html")
print("  Upload the files from:", OUTPUT_DIR)
print("=" * 60)

