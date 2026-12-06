from qnx_porter.target import own_cases


def test_googletest_and_cmocka_summaries():
    out = "[==========] 31 tests from 4 test suites ran.\n[  PASSED  ] 30 tests.\n[  FAILED  ] 1 test, listed below:\n"
    assert own_cases(out) == (30, 31)
    assert own_cases("[==========] 5 test(s) run.\n[  PASSED  ] 5 test(s).\n") == (5, 5)


def test_catch2_doctest_unity_tap():
    assert own_cases("All tests passed (1234 assertions in 56 test cases)") == (56, 56)
    assert own_cases("test cases:  56 |  55 passed | 1 failed\nassertions: 9 | 8 passed | 1 failed") == (55, 56)
    assert own_cases("[doctest] test cases: 12 | 12 passed | 0 failed | 0 skipped") == (12, 12)
    assert own_cases("-----------------------\n19 Tests 1 Failures 2 Ignored\nFAIL\n") == (16, 17)
    assert own_cases("ok 1 - a\nnot ok 2 - b\nok 3 - c # SKIP x\n") == (1, 2)


def test_mbedtls_libcheck_pugixml():
    assert own_cases("----\n\nPASSED (156 / 156 tests (8 skipped))\n") == (148, 148)
    assert own_cases("FAILED (150 / 156 tests (8 skipped))") == (142, 148)
    assert own_cases("Running suite(s): Expat\n100%: Checks: 251, Failures: 0, Errors: 0") == (251, 251)
    assert own_cases("96%: Checks: 50, Failures: 1, Errors: 1") == (48, 50)
    assert own_cases("FAILURE: 7 out of 989 tests failed.") == (982, 989)
    assert own_cases("Success: 1000 tests passed.") == (1000, 1000)


def test_no_summary_is_none():
    assert own_cases("Segmentation fault (core dumped)") is None
