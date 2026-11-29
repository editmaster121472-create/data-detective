const corsHeaders = {
  "Access-Control-Allow-Origin": "https://editmaster121472-create.github.io",
  "Access-Control-Allow-Methods": "POST, OPTIONS",
  "Access-Control-Allow-Headers": "Content-Type",
  "Content-Type": "application/json; charset=utf-8"
};

function json(data, status = 200) {
  return new Response(JSON.stringify(data), { status, headers: corsHeaders });
}

export default {
  async fetch(request, env) {
    if (request.method === "OPTIONS") return new Response(null, { status: 204, headers: corsHeaders });
    if (request.method !== "POST") return json({ error: "صرف POST درخواست کی اجازت ہے۔" }, 405);
    if (!env.GEMINI_API_KEY) return json({ error: "سرور پر Gemini API key ابھی محفوظ نہیں کی گئی۔" }, 503);

    try {
      const body = await request.json();
      if (!Array.isArray(body.messages) || body.messages.length === 0) {
        return json({ error: "براہ کرم اپنا سوال بھیجیں۔" }, 400);
      }
      const messages = body.messages.slice(-12).map((m) => ({
        role: m.role === "assistant" ? "model" : "user",
        parts: [{ text: String(m.content || "").slice(0, 4000) }]
      }));
      if (messages[messages.length - 1].role !== "user") {
        return json({ error: "آخری پیغام صارف کا سوال ہونا چاہیے۔" }, 400);
      }

      const apiResponse = await fetch(
        "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent",
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "x-goog-api-key": env.GEMINI_API_KEY
          },
          body: JSON.stringify({
            systemInstruction: {
              parts: [{ text: "You are ZAHME AI, a helpful, accurate and friendly personal AI assistant. Reply in the same language as the user. If the user writes Urdu, reply in clear natural Urdu script, not Hindi. Be honest about uncertainty. Never claim to control the user's phone or apps. Keep answers useful and clear." }]
            },
            contents: messages,
            generationConfig: { temperature: 0.7, maxOutputTokens: 1200 }
          })
        }
      );

      const result = await apiResponse.json();
      if (!apiResponse.ok) {
        const message = result?.error?.message || "Gemini API نے درخواست قبول نہیں کی۔";
        return json({ error: message }, apiResponse.status === 429 ? 429 : 502);
      }
      const reply = result?.candidates?.[0]?.content?.parts
        ?.map((part) => part.text || "").join("").trim();
      if (!reply) return json({ error: "AI سے قابلِ مطالعہ جواب موصول نہیں ہوا۔" }, 502);
      return json({ reply });
    } catch (error) {
      return json({ error: "درخواست مکمل نہیں ہو سکی: " + String(error.message || error) }, 500);
    }
  }
};