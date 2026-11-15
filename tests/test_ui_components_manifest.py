"""Every exported UI helper is either DISPLAY-only or VALUE-returning; every VALUE-returning one must be exercised by a UI-driven WebKit test (components_qa / dialogs_qa / dialogs2_qa).
Adding a new export forces a decision here, so 'API green, UI broken' cannot slip in through a new component."""
import os, re

T = os.path.dirname(__file__)
JS = os.path.join(T, "..", "app", "katix", "web", "js")

DISPLAY_ONLY = {"h", "$", "clear", "Button", "IconButton", "Field", "Input", "Textarea", "Badge", "Dot", "Card", "Skeleton", "Empty", "ErrorState", "GuideCard", "guideSheet", "toast", "toastErr",
                "trackOverlay", "toAsciiDigits", "markdown", "copyText", "jparts", "fromJalali", "monthLen", "iso", "labelOf"}
# value-returning component -> the marker string that must appear in a UI test file proving it was driven
VALUE = {"Switch": "U.Switch(", "Segmented": "U.Segmented(", "Select": "U.Select(", "Chips": "U.Chips(", "Check": "U.Check(", "Swatches": "U.Swatches(", "Tabs": "U.Tabs(", "CodeInput": "U.CodeInput(",
         "Sheet": "Sheet.close()", "confirmSheet": "confirmSheet(", "totpDialog": "totpDialog(", "withTotp": "sensitive_change(", "datePicker": "the picked day reached the created task"}
UI_TESTS = ["components_qa.py", "dialogs_qa.py", "dialogs2_qa.py", "dialogs3_qa.py", "wizard_qa.py", "sections_qa.py"]


def exports():
    names = set()
    for f in ("ui.js", "jdate.js"):
        names |= set(re.findall(r"^export (?:async )?(?:function|const) ([A-Za-z_$]+)", open(os.path.join(JS, f), encoding="utf-8").read(), re.M))
    return names


def test_every_export_is_classified():
    unknown = exports() - DISPLAY_ONLY - set(VALUE)
    assert not unknown, f"classify these UI exports (display-only or value-returning + a UI test): {sorted(unknown)}"


def test_every_value_returning_component_has_a_ui_driven_test():
    src = "\n".join(open(os.path.join(T, f), encoding="utf-8").read() for f in UI_TESTS)
    missing = {n: m for n, m in VALUE.items() if m not in src}
    assert not missing, f"value-returning components without a UI-driven test: {missing}"
