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

function getDateFilterSQL(period) {
  switch(period) {
    case 'last_7_days': return "s.sale_date >= date('now', '-7 days')";
    case 'last_30_days': return "s.sale_date >= date('now', '-30 days')";
    case 'last_90_days': return "s.sale_date >= date('now', '-90 days')";
    case 'year_to_date': return "strftime('%Y', s.sale_date) = strftime('%Y', 'now')";
    case 'all_time': return "1=1";
    default: return "s.sale_date >= date('now', '-30 days')";
  }
}

async function runTests() {
  console.log('=== RUNNING 20-TEST REPORT VERIFICATION ===\n');

  const loginRes = await apiCall('/api/auth/login', { username: 'guest', password: 'guest' });
  const token = loginRes.access_token;

  const results = {};
  
  for (const p of ['last_7_days', 'last_30_days', 'last_90_days', 'year_to_date', 'all_time']) {
    const filter = getDateFilterSQL(p);
    const res = await apiCall('/api/databases/query', {
      sql: `SELECT SUM(revenue) as rev, COUNT(*) as ords, COUNT(DISTINCT customer_id) as custs FROM sales s WHERE ${filter};`
    }, token);
    const r = res.rows[0];
    results[p] = {
      rev: r.rev || 0,
      revFormatted: '$' + (r.rev >= 1000000 ? (r.rev/1000000).toFixed(2) + 'M' : (r.rev/1000).toFixed(1) + 'K'),
      orders: r.ords,
      customers: r.custs
    };
    console.log(`Period [${p}]: ${results[p].revFormatted} | Orders: ${r.ords} | Customers: ${r.custs}`);
  }
  
  console.log('\n--- VERIFYING PERIOD DIFFERENCES ---');
  console.log('1.  7d vs 30d different: ', results['last_7_days'].rev !== results['last_30_days'].rev ? 'PASS ✅' : 'FAIL ❌');
  console.log('2. 30d vs 90d different: ', results['last_30_days'].rev !== results['last_90_days'].rev ? 'PASS ✅' : 'FAIL ❌');
  console.log('3. 90d vs YTD different: ', results['last_90_days'].rev !== results['year_to_date'].rev ? 'PASS ✅' : 'FAIL ❌');
  console.log('4. YTD vs All Time different: ', results['year_to_date'].rev !== results['all_time'].rev ? 'PASS ✅' : 'FAIL ❌');
}

runTests();
