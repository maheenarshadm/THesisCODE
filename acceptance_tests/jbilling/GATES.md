# Gates: jBilling DMN acceptance test plan

OWNS: acceptance_tests/jbilling/**

Scope: a complete, source-verified acceptance test plan for the C02 jBilling DMN model (16 decisions, 53 rules), whose every test design, UI oracle and technical premise is checked against the DMN files and the jBilling 3.0.1 source it targets.

- [x] G0: this ledger states outcomes that can fail
  CHECK: node "C:/Users/DELL PR/.claude/skills/unlazy/scripts/gate-lint.mjs" GATES.md
  EXPECT: LINT OK
  EVIDENCE: automatic-evidence=v1; definition-sha256=ac2f8bdb4ce2a7109ca44d5265c4adf002c9c278744bab0214ff298d3e355e3d; exit=0; EXPECT=matched; output-sha256=48630b7361dd44ee870917b12c3d19b9d7bdea738aaca16bb04d4cab83b772d2; output-bytes=8; shell=C:\WINDOWS\system32\cmd.exe; cwd=D:\maheen\THesisCODE\.claude\worktrees\dreamy-gagarin-9ddb3b\acceptance_tests\jbilling; path=3f25059c14e2/19 entries

- [x] G1: every rule parsed from the five DMN files is covered by at least one test, and every rule reference in the catalogue exists in the DMN
  CHECK: python plan_checks/check_coverage.py
  EXPECT: coverage verification passed
  EVIDENCE: automatic-evidence=v1; definition-sha256=485efa293aead6a015641e15afbbe5869c3c072a5b549c97dc73c03bf99ad0c2; exit=0; EXPECT=matched; output-sha256=20016f1686664360815987fd0c86107cf89fc491868fb4c42d101a5a26c1c73e; output-bytes=108; shell=C:\WINDOWS\system32\cmd.exe; cwd=D:\maheen\THesisCODE\.claude\worktrees\dreamy-gagarin-9ddb3b\acceptance_tests\jbilling; path=3f25059c14e2/19 entries

- [x] G2: the test catalogue is well-formed (unique ids, known suites, feasibility classes and techniques, no empty steps outside not-reachable tests)
  CHECK: python plan_checks/check_catalogue.py
  EXPECT: catalogue verification passed
  EVIDENCE: automatic-evidence=v1; definition-sha256=be9515610a38a2725982302a8a7208120560494e1046bb654635d21e984fd5a8; exit=0; EXPECT=matched; output-sha256=d9abe414efb8f55aebe805b0bf023f4d3870c6d275d48f300840cc5ef9403e8f; output-bytes=54; shell=C:\WINDOWS\system32\cmd.exe; cwd=D:\maheen\THesisCODE\.claude\worktrees\dreamy-gagarin-9ddb3b\acceptance_tests\jbilling; path=3f25059c14e2/19 entries

- [x] G3: TEST_PLAN.md agrees with test_cases.csv (same tests, covers and feasibility, recomputed traceability and summary figures, required sections present)
  CHECK: python plan_checks/check_plan_consistency.py
  EXPECT: plan consistency verification passed
  EVIDENCE: automatic-evidence=v1; definition-sha256=1f592c9574c456fd64e7a1898e2f9381e5780f4e1419cdf275020d6b42ba9d59; exit=0; EXPECT=matched; output-sha256=c069d3f0a1c1f58975df4159eb59618a403ebd80b46ea8043e360d0547ebf592; output-bytes=110; shell=C:\WINDOWS\system32\cmd.exe; cwd=D:\maheen\THesisCODE\.claude\worktrees\dreamy-gagarin-9ddb3b\acceptance_tests\jbilling; path=3f25059c14e2/19 entries

- [x] G4: each test's declared DMN inputs, evaluated against the DMN tables with their hit policies, select exactly the rules the test claims to cover
  CHECK: python plan_checks/check_designs.py
  EXPECT: design verification passed
  EVIDENCE: automatic-evidence=v1; definition-sha256=077272ae0c1e3305f598f717a8760f24486ca85f62a6554f2bd22c378921d965; exit=0; EXPECT=matched; output-sha256=8a5399dcc782c4541d37f584f83a0a39e39038df258869250261965cd4543083; output-bytes=149; shell=C:\WINDOWS\system32\cmd.exe; cwd=D:\maheen\THesisCODE\.claude\worktrees\dreamy-gagarin-9ddb3b\acceptance_tests\jbilling; path=3f25059c14e2/19 entries

- [x] G5: every quoted UI text in the test cases exists in jBilling's messages, sources or system-data labels, or is a declared test-data value
  CHECK: python plan_checks/check_oracle_text.py
  EXPECT: oracle text verification passed
  EVIDENCE: automatic-evidence=v1; definition-sha256=3d7fef6cb1bbb0297ebf10f9b9ccf9bc89342e70e85142d7649e1149d1f3ba94; exit=0; EXPECT=matched; output-sha256=997748a4934ceb1501727bc9d023894e8286b122e4a87944a7754b4d87d69927; output-bytes=95; shell=C:\WINDOWS\system32\cmd.exe; cwd=D:\maheen\THesisCODE\.claude\worktrees\dreamy-gagarin-9ddb3b\acceptance_tests\jbilling; path=3f25059c14e2/19 entries

- [x] G6: every technical premise the plan relies on holds in the jBilling 3.0.1 source and its shipped system data
  CHECK: python plan_checks/check_premises.py
  EXPECT: premise verification passed
  EVIDENCE: automatic-evidence=v1; definition-sha256=3f6aabdd3eb547547de4aca462ffdf67461109a1bed05a1aa34087f3ef9d24c4; exit=0; EXPECT=matched; output-sha256=451afd23c7214707a920347963f848369d396a631052c1612f4a60d2834caaf6; output-bytes=105; shell=C:\WINDOWS\system32\cmd.exe; cwd=D:\maheen\THesisCODE\.claude\worktrees\dreamy-gagarin-9ddb3b\acceptance_tests\jbilling; path=3f25059c14e2/19 entries

- [x] G7: TEST_PLAN.md and test_cases.csv are exactly what the repository's generator produces from its single test list
  CHECK: python plan_tools/gen_plan.py --check
  EXPECT: regeneration verification passed
  EVIDENCE: automatic-evidence=v1; definition-sha256=d93551fc291a8190d765cf902f2e1c9b976bef0775e08c4ce434ffc804fd6a9a; exit=0; EXPECT=matched; output-sha256=cd0432a29c68cc8797ecc3bffe3d7c2eaacc1dd3981ebbb7cb917e347b52cc44; output-bytes=34; shell=C:\WINDOWS\system32\cmd.exe; cwd=D:\maheen\THesisCODE\.claude\worktrees\dreamy-gagarin-9ddb3b\acceptance_tests\jbilling; path=3f25059c14e2/19 entries

- [x] G8: each plan check rejects a deliberately broken copy of the plan for its intended reason, while the unmodified plan passes all of them
  CHECK: python plan_checks/mutation_controls.py
  EXPECT: mutation control verification passed
  EVIDENCE: automatic-evidence=v1; definition-sha256=760534a722d138227d49c99af8a1ecd1d0ea6d6c4cce4ceee6f74c177dfc6377; exit=0; EXPECT=matched; output-sha256=b0462f4062e103648e9c53dd5d37023f0b0dddf96ded58e4a7597f726efec92a; output-bytes=1159; shell=C:\WINDOWS\system32\cmd.exe; cwd=D:\maheen\THesisCODE\.claude\worktrees\dreamy-gagarin-9ddb3b\acceptance_tests\jbilling; path=3f25059c14e2/19 entries
