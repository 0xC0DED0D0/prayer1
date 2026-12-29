from prayer1.budget import (
	APEX_EXISTING_TXT_HEADROOM,
	PRE_EDNS0_UDP_LIMIT,
	dns_name_wire_length,
	pre_edns0_budget,
)
from prayer1.codec import MAX_TXT_STRING


def test_dns_name_wire_length_counts_labels_and_root():
	assert dns_name_wire_length("example.com") == 1 + 7 + 1 + 3 + 1
	assert dns_name_wire_length("_prayer.example.com") == 1 + 7 + 1 + 7 + 1 + 3 + 1


def test_pre_edns0_budget_for_prayer_owner_is_capped_at_255():
	budget = pre_edns0_budget("_prayer.example.com", apex=False)
	assert budget.headroom == 0
	assert budget.name_wire_len == 21
	# 512 - (12 header + 21 owner + 4 question + 12 RR + 1 string prefix)
	assert budget.txt_budget == min(MAX_TXT_STRING, 512 - 50)
	assert budget.txt_budget == 255
	value = "v=prayer1 +JMJ+ Kyrie, eleison. Amen."
	wire = budget.estimated_wire_size(value)
	assert wire == 12 + 25 + 12 + 1 + len(value.encode("ascii"))
	assert budget.remaining_margin(value) == PRE_EDNS0_UDP_LIMIT - wire
	assert wire < PRE_EDNS0_UDP_LIMIT


def test_pre_edns0_apex_budget_reserves_headroom():
	budget = pre_edns0_budget("example.com", apex=True)
	assert budget.headroom == APEX_EXISTING_TXT_HEADROOM
	assert budget.headroom == 180
	assert budget.name_wire_len == 13
	# 512 - (12 + 13 + 4 + 12 + 1 + 180) = 290, capped at 255
	assert budget.txt_budget == 255
	value = "v=prayer1 Kyrie, eleison."
	wire = budget.estimated_wire_size(value)
	assert wire == 12 + 17 + 12 + 1 + len(value.encode("ascii")) + 180
	assert "180 B apex headroom" in budget.formula


def test_long_owner_name_reduces_txt_budget_below_255():
	domain = ".".join(["a" * 63, "b" * 63, "c" * 63, "d" * 30, "com"])
	owner = f"_prayer.{domain}"
	budget = pre_edns0_budget(owner, apex=False)
	assert budget.name_wire_len > 228
	assert budget.txt_budget < MAX_TXT_STRING
	assert budget.txt_budget == PRE_EDNS0_UDP_LIMIT - (12 + budget.name_wire_len + 4 + 12 + 1)


def test_long_apex_name_with_headroom_reduces_txt_budget():
	owner = "abcdefghijklmnopqrstuvwxyz0123456789.example.com"
	budget = pre_edns0_budget(owner, apex=True)
	assert budget.txt_budget < MAX_TXT_STRING
	assert budget.txt_budget == PRE_EDNS0_UDP_LIMIT - (
		12 + budget.name_wire_len + 4 + 12 + 1 + APEX_EXISTING_TXT_HEADROOM
	)
