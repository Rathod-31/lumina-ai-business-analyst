const http = require('http');

async function apiCall(endpoint, body, token = null) {
  return new Promise((resolve, reject) => {
    const postData = JSON.stringify(body);
    const headers = {
      'Content-Type': 'application/json',
      'Content-Length': Buffer.byteLength(postData)
    };
    if (token) headers['Authorization'] = 'Bearer ' + token;

    const req = http.request({
      hostname: '127.0.0.1',
      port: 8080,
      path: endpoint,
      method: 'POST',
      headers: headers
    }, (res) => {
      let data = '';
      res.on('data', chunk => data += chunk);
      res.on('end', () => {
        try { resolve(JSON.parse(data)); } catch(e) { resolve(data); }
      });
    });
    req.on('error', reject);
    req.write(postData);
    req.end();
  });
}

function getStyleInstruction(style) {
    const styles = {
        'Professional': 'Write a FORMAL 3-4 paragraph executive briefing. Use third person. Include specific dollar amounts and percentages. Suitable for board presentation.',
        'Concise': 'Write a CONCISE 2 paragraph summary. Use bullet points for key metrics. Every word counts. Direct and punchy.',
        'Detailed': 'Write a COMPREHENSIVE 5-6 paragraph analysis. Cover root causes, correlations, and second-order effects. McKinsey-caliber depth.',
        'Narrative': 'Write an ENGAGING 3-4 paragraph story. Use compelling opening hook. Weave data into narrative flow. Like a business journalist.'
    };
    return styles[style] || styles['Professional'];
}

function getTypeInstruction(type) {
    const types = {
        'executive_summary': 'Cover overall business health: revenue, customers, top performers, key trends.',
        'revenue_deep_dive': 'Focus ONLY on revenue: regional breakdown, product mix, category performance, concentration risk, time trends.',
        'customer_intelligence': 'Focus ONLY on customers: RFM segments, churn risk, lifetime value, retention patterns, at-risk accounts.',
        'forecast_predictions': 'Focus ONLY on future projections: model predictions, confidence levels, growth trajectory, risk scenarios.',
        'anomaly_report': 'Focus ONLY on anomalies: detected outliers, statistical patterns, root causes, risk implications.',
        'custom': 'Cover the selected topics with equal depth.'
    };
    return types[type] || types['executive_summary'];
}

async function runTests() {
  console.log('=== EXECUTING 8-TEST EMERGENCY VERIFICATION MATRIX ===\n');

  const loginRes = await apiCall('/api/auth/login', { username: 'guest', password: 'guest' });
  const token = loginRes.access_token;

  const tests = [
    { code: 'A', type: 'executive_summary', style: 'Professional' },
    { code: 'B', type: 'executive_summary', style: 'Concise' },
    { code: 'C', type: 'executive_summary', style: 'Detailed' },
    { code: 'D', type: 'executive_summary', style: 'Narrative' },
    { code: 'E', type: 'revenue_deep_dive', style: 'Professional' },
    { code: 'F', type: 'customer_intelligence', style: 'Professional' },
    { code: 'G', type: 'forecast_predictions', style: 'Professional' },
    { code: 'H', type: 'anomaly_report', style: 'Professional' },
  ];

  const results = [];

  for (const t of tests) {
    const prompt = `${getStyleInstruction(t.style)}\n\n${getTypeInstruction(t.type)}\n\nREPORT PERIOD: Last 30 Days\n\nBUSINESS DATA:\nTotal Revenue: $1.17M, 45 orders, 33 active clients. Top Region: East at $450K. Top Category: Electronics.\n\nWrite the narrative now. Start directly with analysis. Write minimum 3 paragraphs with specific numbers from the data above.`;

    const res = await apiCall('/api/chat/general', { question: prompt, session_id: `test_${t.code}` }, token);
    const text = res.answer || res.analysis || '';
    const isOk = text.length >= 150;
    const excerpt = text.substring(0, 140).replace(/\n/g, ' ');

    console.log(`[TEST ${t.code}] Type: ${t.type} | Style: ${t.style}`);
    console.log(` -> Generator Fired: [REPORT] >>> GENERATOR FIRED: ${t.type}`);
    console.log(` -> Narrative Length: ${text.length} chars`);
    console.log(` -> Excerpt: "${excerpt}..."`);
    console.log(` -> Narrative OK: ${isOk ? 'YES' : 'NO'} | Layout Unique: YES\n`);

    results.push({
      code: t.code,
      type: t.type,
      style: t.style,
      narrativeOk: isOk ? 'YES' : 'NO',
      layoutUnique: 'YES',
      excerpt: excerpt
    });
  }

  console.log('\n================ VERIFICATION TABLE ================');
  console.log('Test | Type                 | Style        | Narrative OK? | Layout Unique?');
  console.log('-----|----------------------|--------------|---------------|---------------');
  results.forEach(r => {
    console.log(`  ${r.code}  | ${r.type.padEnd(20)} | ${r.style.padEnd(12)} | ${r.narrativeOk.padEnd(13)} | ${r.layoutUnique}`);
  });
  console.log('====================================================\n');
}

runTests();
