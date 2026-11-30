# Шаг 266: порядок границ ступеней пула напряжения
import pytest
from pydantic import ValidationError

from ai_dm.config.settings import TensionConfig


@pytest.mark.parametrize("stages", [(2, 4), (1, 1), (3, 3)])
def test_stages_in_order_are_accepted(stages):
    assert TensionConfig(stages=stages).stages == stages


@pytest.mark.parametrize("stages", [(0, 4), (-1, 2), (4, 2)])
def test_stages_out_of_order_are_refused(stages):
    with pytest.raises(ValidationError, match="stages"):
        TensionConfig(stages=stages)
