// k6 load test for the success ping (GET /ping/<uuid>), risk P7 / exit criterion EC4.
// Run (server started and seeded first):
//   k6 run -e VUS=1 -e CHECK_UUID=<uuid> --summary-export=run1.json tests/team/perf/ping.js
//   k6 run -e VUS=5 -e CHECK_UUID=<uuid> --summary-export=run3.json tests/team/perf/ping.js
import http from 'k6/http';
import { sleep } from 'k6';

const VUS = Number(__ENV.VUS || 1);
const CODE = __ENV.CHECK_UUID; // uuid of a seeded check
const BASE = __ENV.BASE_URL || 'http://localhost:8000';

http.setResponseCallback(http.expectedStatuses(200));

export const options = {
  scenarios: {
    warmup: { executor: 'constant-vus', vus: VUS, duration: '10s', tags: { phase: 'warmup' } },
    measured: { executor: 'constant-vus', vus: VUS, duration: '60s', startTime: '10s', tags: { phase: 'measured' } },
  },
  thresholds: {
    'http_req_duration{phase:measured}': ['p(95)<500'],
    'http_req_failed{phase:measured}': ['rate<0.01'],
    'http_reqs{phase:measured}': ['count>0'],
  },
};

export default function () {
  http.get(BASE + '/ping/' + CODE);
  sleep(0.1);
}
