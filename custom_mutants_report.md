# Custom mutation results

Applied: 21  Killed: 21  Survived: 0  Score: 100.0%

| Id | Operator | Rule / change | Result | Last pytest line |
|---|---|---|---|---|
| B1 | BOUNDARY | BR1 grace min 60 -> 59 | KILLED | 1 failed, 249 passed in 4.24s |
| B2 | BOUNDARY | BR1 grace min 60 -> 61 | KILLED | 1 failed, 251 passed in 3.74s |
| B3 | BOUNDARY | BR1 grace max -> 31535999 | KILLED | 1 failed, 257 passed in 3.87s |
| B4 | BOUNDARY | BR1 grace max -> 31536001 | KILLED | 1 failed, 259 passed in 3.98s |
| B5 | BOUNDARY | BR1 timeout min 60 -> 59 | KILLED | 1 failed, 18 passed in 3.22s |
| B6 | BOUNDARY | BR1 timeout min 60 -> 61 | KILLED | 1 failed, 250 passed in 4.84s |
| B7 | BOUNDARY | BR1 timeout max -> 31535999 | KILLED | 1 failed, 256 passed in 4.51s |
| B8 | BOUNDARY | BR1 timeout max -> 31536001 | KILLED | 1 failed, 164 passed in 3.51s |
| C1 | CONNECTIVE | BR2 and -> or | KILLED | 1 failed, 25 passed in 3.05s |
| C2 | CONNECTIVE | BR2 drop manual_resume | KILLED | 1 failed, 25 passed in 2.81s |
| C3 | CONNECTIVE | BR2 drop paused | KILLED | 1 failed, 84 passed in 3.32s |
| C4 | CONNECTIVE | start mark: or -> and | KILLED | 1 failed, 30 passed in 3.28s |
| C5 | CONNECTIVE | S3 upload: and -> or | KILLED | 1 failed, 34 passed in 2.97s |
| S1 | STATUS | BR3 swap up/down | KILLED | 1 failed, 20 passed in 2.79s |
| S2 | STATUS | BR3 fail never gives down | KILLED | 1 failed, 21 passed in 3.20s |
| S3 | STATUS | BR3 success never gives up | KILLED | 1 failed, 20 passed in 2.71s |
| S4 | STATUS | BR3 flip only when status is unchanged | KILLED | 1 failed, 20 passed in 2.88s |
| T1 | THRESHOLD | body limit 100: > to >= | KILLED | 1 failed, 35 passed in 2.96s |
| T2 | THRESHOLD | user agent cut 200 -> 199 | KILLED | 1 failed, 37 passed in 3.01s |
| T3 | THRESHOLD | user agent cut 200 -> 201 | KILLED | 1 failed, 37 passed in 3.03s |
| T4 | THRESHOLD | prune every 100th ping -> 99th | KILLED | 1 failed, 38 passed in 2.95s |
