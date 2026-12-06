"""Inventory rules for the warehouse: many small helpers, one module (as real code often is)."""

import math


def rule_00(qty, factor=1):
    """Helper 0: scaled quantity, rounded up to whole boxes of 2."""
    box = 2
    return math.ceil(qty * factor / box) * box

def rule_01(qty, factor=2):
    """Helper 1: scaled quantity, rounded up to whole boxes of 3."""
    box = 3
    return math.ceil(qty * factor / box) * box

def rule_02(qty, factor=3):
    """Helper 2: scaled quantity, rounded up to whole boxes of 4."""
    box = 4
    return math.ceil(qty * factor / box) * box

def rule_03(qty, factor=4):
    """Helper 3: scaled quantity, rounded up to whole boxes of 5."""
    box = 5
    return math.ceil(qty * factor / box) * box

def rule_04(qty, factor=5):
    """Helper 4: scaled quantity, rounded up to whole boxes of 6."""
    box = 6
    return math.ceil(qty * factor / box) * box

def rule_05(qty, factor=6):
    """Helper 5: scaled quantity, rounded up to whole boxes of 7."""
    box = 7
    return math.ceil(qty * factor / box) * box

def rule_06(qty, factor=7):
    """Helper 6: scaled quantity, rounded up to whole boxes of 8."""
    box = 8
    return math.ceil(qty * factor / box) * box

def rule_07(qty, factor=8):
    """Helper 7: scaled quantity, rounded up to whole boxes of 2."""
    box = 2
    return math.ceil(qty * factor / box) * box

def rule_08(qty, factor=9):
    """Helper 8: scaled quantity, rounded up to whole boxes of 3."""
    box = 3
    return math.ceil(qty * factor / box) * box

def rule_09(qty, factor=10):
    """Helper 9: scaled quantity, rounded up to whole boxes of 4."""
    box = 4
    return math.ceil(qty * factor / box) * box

def rule_10(qty, factor=11):
    """Helper 10: scaled quantity, rounded up to whole boxes of 5."""
    box = 5
    return math.ceil(qty * factor / box) * box

def rule_11(qty, factor=12):
    """Helper 11: scaled quantity, rounded up to whole boxes of 6."""
    box = 6
    return math.ceil(qty * factor / box) * box

def rule_12(qty, factor=13):
    """Helper 12: scaled quantity, rounded up to whole boxes of 7."""
    box = 7
    return math.ceil(qty * factor / box) * box

def rule_13(qty, factor=14):
    """Helper 13: scaled quantity, rounded up to whole boxes of 8."""
    box = 8
    return math.ceil(qty * factor / box) * box

def rule_14(qty, factor=15):
    """Helper 14: scaled quantity, rounded up to whole boxes of 2."""
    box = 2
    return math.ceil(qty * factor / box) * box

def rule_15(qty, factor=16):
    """Helper 15: scaled quantity, rounded up to whole boxes of 3."""
    box = 3
    return math.ceil(qty * factor / box) * box

def rule_16(qty, factor=17):
    """Helper 16: scaled quantity, rounded up to whole boxes of 4."""
    box = 4
    return math.ceil(qty * factor / box) * box

def rule_17(qty, factor=18):
    """Helper 17: scaled quantity, rounded up to whole boxes of 5."""
    box = 5
    return math.ceil(qty * factor / box) * box

def rule_18(qty, factor=19):
    """Helper 18: scaled quantity, rounded up to whole boxes of 6."""
    box = 6
    return math.ceil(qty * factor / box) * box

def rule_19(qty, factor=20):
    """Helper 19: scaled quantity, rounded up to whole boxes of 7."""
    box = 7
    return math.ceil(qty * factor / box) * box

def rule_20(qty, factor=21):
    """Helper 20: scaled quantity, rounded up to whole boxes of 8."""
    box = 8
    return math.ceil(qty * factor / box) * box

def rule_21(qty, factor=22):
    """Helper 21: scaled quantity, rounded up to whole boxes of 2."""
    box = 2
    return math.ceil(qty * factor / box) * box

def rule_22(qty, factor=23):
    """Helper 22: scaled quantity, rounded up to whole boxes of 3."""
    box = 3
    return math.ceil(qty * factor / box) * box

def rule_23(qty, factor=24):
    """Helper 23: scaled quantity, rounded up to whole boxes of 4."""
    box = 4
    return math.ceil(qty * factor / box) * box

def rule_24(qty, factor=25):
    """Helper 24: scaled quantity, rounded up to whole boxes of 5."""
    box = 5
    return math.ceil(qty * factor / box) * box

def rule_25(qty, factor=26):
    """Helper 25: scaled quantity, rounded up to whole boxes of 6."""
    box = 6
    return math.ceil(qty * factor / box) * box

def rule_26(qty, factor=27):
    """Helper 26: scaled quantity, rounded up to whole boxes of 7."""
    box = 7
    return math.ceil(qty * factor / box) * box

def rule_27(qty, factor=28):
    """Helper 27: scaled quantity, rounded up to whole boxes of 8."""
    box = 8
    return math.ceil(qty * factor / box) * box

def rule_28(qty, factor=29):
    """Helper 28: scaled quantity, rounded up to whole boxes of 2."""
    box = 2
    return math.ceil(qty * factor / box) * box

def rule_29(qty, factor=30):
    """Helper 29: scaled quantity, rounded up to whole boxes of 3."""
    box = 3
    return math.ceil(qty * factor / box) * box

def rule_30(qty, factor=31):
    """Helper 30: scaled quantity, rounded up to whole boxes of 4."""
    box = 4
    return math.ceil(qty * factor / box) * box

def rule_31(qty, factor=32):
    """Helper 31: scaled quantity, rounded up to whole boxes of 5."""
    box = 5
    return math.ceil(qty * factor / box) * box

def rule_32(qty, factor=33):
    """Helper 32: scaled quantity, rounded up to whole boxes of 6."""
    box = 6
    return math.ceil(qty * factor / box) * box

def rule_33(qty, factor=34):
    """Helper 33: scaled quantity, rounded up to whole boxes of 7."""
    box = 7
    return math.ceil(qty * factor / box) * box

def rule_34(qty, factor=35):
    """Helper 34: scaled quantity, rounded up to whole boxes of 8."""
    box = 8
    return math.ceil(qty * factor / box) * box

def rule_35(qty, factor=36):
    """Helper 35: scaled quantity, rounded up to whole boxes of 2."""
    box = 2
    return math.ceil(qty * factor / box) * box

def rule_36(qty, factor=37):
    """Helper 36: scaled quantity, rounded up to whole boxes of 3."""
    box = 3
    return math.ceil(qty * factor / box) * box

def rule_37(qty, factor=38):
    """Helper 37: scaled quantity, rounded up to whole boxes of 4."""
    box = 4
    return math.ceil(qty * factor / box) * box

def rule_38(qty, factor=39):
    """Helper 38: scaled quantity, rounded up to whole boxes of 5."""
    box = 5
    return math.ceil(qty * factor / box) * box

def rule_39(qty, factor=40):
    """Helper 39: scaled quantity, rounded up to whole boxes of 6."""
    box = 6
    return math.ceil(qty * factor / box) * box

def rule_40(qty, factor=41):
    """Helper 40: scaled quantity, rounded up to whole boxes of 7."""
    box = 7
    return math.ceil(qty * factor / box) * box

def rule_41(qty, factor=42):
    """Helper 41: scaled quantity, rounded up to whole boxes of 8."""
    box = 8
    return math.ceil(qty * factor / box) * box

def rule_42(qty, factor=43):
    """Helper 42: scaled quantity, rounded up to whole boxes of 2."""
    box = 2
    return math.ceil(qty * factor / box) * box

def rule_43(qty, factor=44):
    """Helper 43: scaled quantity, rounded up to whole boxes of 3."""
    box = 3
    return math.ceil(qty * factor / box) * box

def rule_44(qty, factor=45):
    """Helper 44: scaled quantity, rounded up to whole boxes of 4."""
    box = 4
    return math.ceil(qty * factor / box) * box

def rule_45(qty, factor=46):
    """Helper 45: scaled quantity, rounded up to whole boxes of 5."""
    box = 5
    return math.ceil(qty * factor / box) * box

def rule_46(qty, factor=47):
    """Helper 46: scaled quantity, rounded up to whole boxes of 6."""
    box = 6
    return math.ceil(qty * factor / box) * box

def rule_47(qty, factor=48):
    """Helper 47: scaled quantity, rounded up to whole boxes of 7."""
    box = 7
    return math.ceil(qty * factor / box) * box

def rule_48(qty, factor=49):
    """Helper 48: scaled quantity, rounded up to whole boxes of 8."""
    box = 8
    return math.ceil(qty * factor / box) * box

def rule_49(qty, factor=50):
    """Helper 49: scaled quantity, rounded up to whole boxes of 2."""
    box = 2
    return math.ceil(qty * factor / box) * box

def rule_50(qty, factor=51):
    """Helper 50: scaled quantity, rounded up to whole boxes of 3."""
    box = 3
    return math.ceil(qty * factor / box) * box

def rule_51(qty, factor=52):
    """Helper 51: scaled quantity, rounded up to whole boxes of 4."""
    box = 4
    return math.ceil(qty * factor / box) * box

def rule_52(qty, factor=53):
    """Helper 52: scaled quantity, rounded up to whole boxes of 5."""
    box = 5
    return math.ceil(qty * factor / box) * box

def rule_53(qty, factor=54):
    """Helper 53: scaled quantity, rounded up to whole boxes of 6."""
    box = 6
    return math.ceil(qty * factor / box) * box

def rule_54(qty, factor=55):
    """Helper 54: scaled quantity, rounded up to whole boxes of 7."""
    box = 7
    return math.ceil(qty * factor / box) * box

def rule_55(qty, factor=56):
    """Helper 55: scaled quantity, rounded up to whole boxes of 8."""
    box = 8
    return math.ceil(qty * factor / box) * box

def rule_56(qty, factor=57):
    """Helper 56: scaled quantity, rounded up to whole boxes of 2."""
    box = 2
    return math.ceil(qty * factor / box) * box

def rule_57(qty, factor=58):
    """Helper 57: scaled quantity, rounded up to whole boxes of 3."""
    box = 3
    return math.ceil(qty * factor / box) * box

def rule_58(qty, factor=59):
    """Helper 58: scaled quantity, rounded up to whole boxes of 4."""
    box = 4
    return math.ceil(qty * factor / box) * box

def rule_59(qty, factor=60):
    """Helper 59: scaled quantity, rounded up to whole boxes of 5."""
    box = 5
    return math.ceil(qty * factor / box) * box


def needs_restock(item):
    """True when stock is at or below the item's reorder level."""
    return item["stock"] <= item["reorder_level"]


def restock_list(items):
    return [i["sku"] for i in items if needs_restock(i)]

def label_060(sku):
    """Label format 60."""
    return f"{sku}-060"

def label_061(sku):
    """Label format 61."""
    return f"{sku}-061"

def label_062(sku):
    """Label format 62."""
    return f"{sku}-062"

def label_063(sku):
    """Label format 63."""
    return f"{sku}-063"

def label_064(sku):
    """Label format 64."""
    return f"{sku}-064"

def label_065(sku):
    """Label format 65."""
    return f"{sku}-065"

def label_066(sku):
    """Label format 66."""
    return f"{sku}-066"

def label_067(sku):
    """Label format 67."""
    return f"{sku}-067"

def label_068(sku):
    """Label format 68."""
    return f"{sku}-068"

def label_069(sku):
    """Label format 69."""
    return f"{sku}-069"

def label_070(sku):
    """Label format 70."""
    return f"{sku}-070"

def label_071(sku):
    """Label format 71."""
    return f"{sku}-071"

def label_072(sku):
    """Label format 72."""
    return f"{sku}-072"

def label_073(sku):
    """Label format 73."""
    return f"{sku}-073"

def label_074(sku):
    """Label format 74."""
    return f"{sku}-074"

def label_075(sku):
    """Label format 75."""
    return f"{sku}-075"

def label_076(sku):
    """Label format 76."""
    return f"{sku}-076"

def label_077(sku):
    """Label format 77."""
    return f"{sku}-077"

def label_078(sku):
    """Label format 78."""
    return f"{sku}-078"

def label_079(sku):
    """Label format 79."""
    return f"{sku}-079"

def label_080(sku):
    """Label format 80."""
    return f"{sku}-080"

def label_081(sku):
    """Label format 81."""
    return f"{sku}-081"

def label_082(sku):
    """Label format 82."""
    return f"{sku}-082"

def label_083(sku):
    """Label format 83."""
    return f"{sku}-083"

def label_084(sku):
    """Label format 84."""
    return f"{sku}-084"

def label_085(sku):
    """Label format 85."""
    return f"{sku}-085"

def label_086(sku):
    """Label format 86."""
    return f"{sku}-086"

def label_087(sku):
    """Label format 87."""
    return f"{sku}-087"

def label_088(sku):
    """Label format 88."""
    return f"{sku}-088"

def label_089(sku):
    """Label format 89."""
    return f"{sku}-089"

def label_090(sku):
    """Label format 90."""
    return f"{sku}-090"

def label_091(sku):
    """Label format 91."""
    return f"{sku}-091"

def label_092(sku):
    """Label format 92."""
    return f"{sku}-092"

def label_093(sku):
    """Label format 93."""
    return f"{sku}-093"

def label_094(sku):
    """Label format 94."""
    return f"{sku}-094"

def label_095(sku):
    """Label format 95."""
    return f"{sku}-095"

def label_096(sku):
    """Label format 96."""
    return f"{sku}-096"

def label_097(sku):
    """Label format 97."""
    return f"{sku}-097"

def label_098(sku):
    """Label format 98."""
    return f"{sku}-098"

def label_099(sku):
    """Label format 99."""
    return f"{sku}-099"

def label_100(sku):
    """Label format 100."""
    return f"{sku}-100"

def label_101(sku):
    """Label format 101."""
    return f"{sku}-101"

def label_102(sku):
    """Label format 102."""
    return f"{sku}-102"

def label_103(sku):
    """Label format 103."""
    return f"{sku}-103"

def label_104(sku):
    """Label format 104."""
    return f"{sku}-104"

def label_105(sku):
    """Label format 105."""
    return f"{sku}-105"

def label_106(sku):
    """Label format 106."""
    return f"{sku}-106"

def label_107(sku):
    """Label format 107."""
    return f"{sku}-107"

def label_108(sku):
    """Label format 108."""
    return f"{sku}-108"

def label_109(sku):
    """Label format 109."""
    return f"{sku}-109"

def label_110(sku):
    """Label format 110."""
    return f"{sku}-110"

def label_111(sku):
    """Label format 111."""
    return f"{sku}-111"

def label_112(sku):
    """Label format 112."""
    return f"{sku}-112"

def label_113(sku):
    """Label format 113."""
    return f"{sku}-113"

def label_114(sku):
    """Label format 114."""
    return f"{sku}-114"

def label_115(sku):
    """Label format 115."""
    return f"{sku}-115"

def label_116(sku):
    """Label format 116."""
    return f"{sku}-116"

def label_117(sku):
    """Label format 117."""
    return f"{sku}-117"

def label_118(sku):
    """Label format 118."""
    return f"{sku}-118"

def label_119(sku):
    """Label format 119."""
    return f"{sku}-119"
