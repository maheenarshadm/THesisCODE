# Gates: jBilling acceptance-test run (2026-12-08)

OWNS: acceptance_tests/jbilling/run/**, acceptance_tests/jbilling/ACCEPTANCE_TEST_REPORT.md

Scope: run the 22 product-free tests of TEST_PLAN.md against the real jBilling 3.0.1 through its front end, classify
the other 50 per the user's decisions (category defect, SQL precondition refused, not reachable), and write a Markdown
report whose numbers are recomputed from the results.

- [x] G1: The pilot database state was backed up before the reset.
  CHECK: node check_run.mjs backup
  EXPECT: OK backup
  CWD: .
  EVIDENCE: automatic-evidence=v1; definition-sha256=a001013835979cde9445f8cfeb4dfcdfb46d7ec9e38aefa41ba550e10875295f; exit=0; EXPECT=matched; output-sha256=8ba70056a26bdab488e7bf06abbcf0b8bcea7a373fbe768069875a28bd9adaf5; output-bytes=10; shell=C:\WINDOWS\system32\cmd.exe; cwd=D:\maheen\THesisCODE\.claude\worktrees\dreamy-gagarin-9ddb3b\acceptance_tests\jbilling\run; path=d8ea106a4ab1/27 entries

- [x] G2: The run started from the system-data-only state (no company, no user before sign-up).
  CHECK: node check_run.mjs reset
  EXPECT: OK reset
  CWD: .
  EVIDENCE: automatic-evidence=v1; definition-sha256=644ca8eb93e24427ad1e70af5a37f8176d81f5b190ddddd44e04d2a33c5ce5a0; exit=0; EXPECT=matched; output-sha256=4f5ad6b761430e7330bf6228eaee767d89e16df7bb1d69db0e01a416423d8363; output-bytes=9; shell=C:\WINDOWS\system32\cmd.exe; cwd=D:\maheen\THesisCODE\.claude\worktrees\dreamy-gagarin-9ddb3b\acceptance_tests\jbilling\run; path=d8ea106a4ab1/27 entries

- [x] G3: Results contain each of the plan's 72 test ids exactly once.
  CHECK: node check_run.mjs ids
  EXPECT: OK ids
  CWD: .
  EVIDENCE: automatic-evidence=v1; definition-sha256=abc14cc1208918c4bc4864427cb4e24836ceb701d4e0abe75c531534ccdb9eae; exit=0; EXPECT=matched; output-sha256=cb701dcd1e9859dd14f4d9eb2ca2dd34564d2bc9c3498498ce0ce3be5ecbcb53; output-bytes=7; shell=C:\WINDOWS\system32\cmd.exe; cwd=D:\maheen\THesisCODE\.claude\worktrees\dreamy-gagarin-9ddb3b\acceptance_tests\jbilling\run; path=d8ea106a4ab1/27 entries

- [x] G4: Every test has the status the decisions require: 22 runnable PASS/FAIL, TAX-07/CUR-03 BLOCKED (SQL), CFG-03/PAY-07 UNTESTABLE, the rest BLOCKED by the item_type.internal defect.
  CHECK: node check_run.mjs status
  EXPECT: OK status
  CWD: .
  EVIDENCE: automatic-evidence=v1; definition-sha256=74255abc3c2283c41c101d62082a1d3a91780c994aeb2df24ce175739e964c8e; exit=0; EXPECT=matched; output-sha256=4b72e75629f8183432453f42014d87aa480ce51296e7a827a2852342bd232935; output-bytes=10; shell=C:\WINDOWS\system32\cmd.exe; cwd=D:\maheen\THesisCODE\.claude\worktrees\dreamy-gagarin-9ddb3b\acceptance_tests\jbilling\run; path=d8ea106a4ab1/27 entries

- [x] G5: Every executed test records expected, observed, assertion checks consistent with its verdict, evidence and execution time.
  CHECK: node check_run.mjs evidence
  EXPECT: OK evidence
  CWD: .
  EVIDENCE: automatic-evidence=v1; definition-sha256=31e4a7e0c38e9c9962716552bc627208ba32662ef0d2a93eae2fd3b8cd742043; exit=0; EXPECT=matched; output-sha256=1f0dbc67c89cf85f5a9adf56a3734a117025387bae601f57d483d57f0231c430; output-bytes=12; shell=C:\WINDOWS\system32\cmd.exe; cwd=D:\maheen\THesisCODE\.claude\worktrees\dreamy-gagarin-9ddb3b\acceptance_tests\jbilling\run; path=d8ea106a4ab1/27 entries

- [x] G6: The scheduled ageing run really happened after the restart and the AGE tests cite it.
  CHECK: node check_run.mjs ageing
  EXPECT: OK ageing
  CWD: .
  EVIDENCE: automatic-evidence=v1; definition-sha256=6dec597b40daa84aa9c314393f504a42772e5f04f156c697a74755f83c3e11dc; exit=0; EXPECT=matched; output-sha256=4089db30e968485ed6827675954ea71a259403fa8db0b696c0aa61733dd7a310; output-bytes=10; shell=C:\WINDOWS\system32\cmd.exe; cwd=D:\maheen\THesisCODE\.claude\worktrees\dreamy-gagarin-9ddb3b\acceptance_tests\jbilling\run; path=d8ea106a4ab1/27 entries

- [x] G7: The Markdown report lists every test and its status counts and pass rate equal the results.
  CHECK: node check_run.mjs report
  EXPECT: OK report
  CWD: .
  EVIDENCE: automatic-evidence=v1; definition-sha256=6a52a7f5a5ded55429c1b9896f55a12c871bb4d3b9a00e061981828003f1d238; exit=0; EXPECT=matched; output-sha256=ee8137dc7a86cf2af6656457d61eabcfcc00e40079842270f5b97cb3e8f30903; output-bytes=10; shell=C:\WINDOWS\system32\cmd.exe; cwd=D:\maheen\THesisCODE\.claude\worktrees\dreamy-gagarin-9ddb3b\acceptance_tests\jbilling\run; path=d8ea106a4ab1/27 entries

- [x] G8: Each checker rejects a corrupted copy of the results (positive controls for G2-G7).
  CHECK: node check_run.mjs selftest
  EXPECT: OK selftest
  CWD: .
  EVIDENCE: automatic-evidence=v1; definition-sha256=20812eafdb2688452ef8a85cd9d1dba278b82b42fe3bd85d78616ed7446aac49; exit=0; EXPECT=matched; output-sha256=cd2802e98f46ebec82467ec6ac41364558f939feaaf6a25d6b6a7979ba0f64c4; output-bytes=12; shell=C:\WINDOWS\system32\cmd.exe; cwd=D:\maheen\THesisCODE\.claude\worktrees\dreamy-gagarin-9ddb3b\acceptance_tests\jbilling\run; path=d8ea106a4ab1/27 entries

- [x] G9: Every verdict was reviewed against the page/log evidence (not only the script's own assertion), and any FAIL was checked for a test-harness cause before being reported as a jBilling deviation.
  EVIDENCE: manual review 2026-12-08 of out/results.json and ACCEPTANCE_TEST_REPORT.md. CFG: each verdict backed by the page message plus the config read back after re-opening the screen. PAY: flash message + payment/show Payment Result + Remaining Balance + customer Total Owed agree for each of PAY-01..06. BLK: pref 43 value, blacklist screen and Inspector text agree. AGE-07/09/10: each cites its own BasicAgeingTask log line at 08:49:00 (07: '+ 30 days is after today'; 09: 'status has expired'; 10: '+ 1 days is after today'); AGE-A control GA-ctl moved Overdue 2 -> Suspended. AGE-10 FAIL harness check: back-date really applied (log shows last change 2026-12-07 10:49:00.0), step config read back Overdue=1, run happened for this customer; jBilling compares date-times (10:49 next day > 08:49), so the FAIL is the deviation predicted in plan section 7, not a harness fault.
