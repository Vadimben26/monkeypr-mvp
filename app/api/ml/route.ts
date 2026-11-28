import { NextResponse } from "next/server";

// Server-side proxy to our ML model hosted on PythonAnywhere (code in /ml).
// Called from the server to avoid CORS issues and to keep one stable URL.
const ML_API_URL = process.env.ML_API_URL || "https://monkeypr.pythonanywhere.com/api/predict";

export async function GET() {
  // Lets anyone check which model the app is connected to.
  const base = ML_API_URL.replace(/\/api\/predict$/, "");
  try {
    const r = await fetch(`${base}/api/health`, { cache: "no-store" });
    return NextResponse.json({ endpoint: ML_API_URL, health: await r.json() });
  } catch {
    return NextResponse.json({ endpoint: ML_API_URL, health: null }, { status: 502 });
  }
}

export async function POST(req: Request) {
  let transactions: unknown;
  try {
    ({ transactions } = await req.json());
  } catch {
    return NextResponse.json({ error: "Invalid request" }, { status: 400 });
  }
  if (!Array.isArray(transactions) || transactions.length === 0 || transactions.length > 30) {
    return NextResponse.json({ error: "Send 1–30 transactions" }, { status: 400 });
  }

  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), 10000);
  try {
    const r = await fetch(ML_API_URL, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ transactions }),
      signal: ctrl.signal,
      cache: "no-store",
    });
    const data = await r.json();
    if (!r.ok || !Array.isArray(data.results)) {
      return NextResponse.json({ error: data?.error || `Model returned HTTP ${r.status}`, endpoint: ML_API_URL }, { status: 502 });
    }
    const results = data.results.map((x: Record<string, unknown>) => ({ ...x, ok: true }));
    return NextResponse.json({ results, endpoint: ML_API_URL });
  } catch (e) {
    return NextResponse.json(
      { error: e instanceof Error ? e.message : "Model unreachable", endpoint: ML_API_URL },
      { status: 502 }
    );
  } finally {
    clearTimeout(timer);
  }
}
