from __future__ import annotations

from types import MappingProxyType
from typing import Any, Final, Mapping

_QUOTATIONS_CATALOG: Final[
    tuple[tuple[tuple[str, ...], Mapping[str, Any]], ...]
] = (
    (
        ("пшеница 4", "4 кл", "4 класс"),
        MappingProxyType(
            {
                "crop": "Пшеница 4 класс",
                "max_price_with_vat_cpt_rub": 14600,
                "max_price_with_vat_exw_rub": 14000,
                "max_price_no_vat_cpt_rub": 13100,
                "max_price_no_vat_exw_rub": 12600,
                "vat_info": "НДС 10% (УПД) или Без НДС (КФХ/ЕСХН)",
                "intake_quota_tons": 1800,
                "elevator": "Элеватор «Южный Колос» (ст. Павловская, ул. Элеваторная, 14)",
                "gost": "ГОСТ 9353-2016 (влажность ≤ 14.0%, протеин ≥ 11.5%)",
            }
        ),
    ),
    (
        ("пшеница 3", "3 кл", "3 класс"),
        MappingProxyType(
            {
                "crop": "Пшеница 3 класс",
                "max_price_with_vat_cpt_rub": 15800,
                "max_price_with_vat_exw_rub": 15200,
                "max_price_no_vat_cpt_rub": 14200,
                "max_price_no_vat_exw_rub": 13700,
                "vat_info": "НДС 10% (УПД) или Без НДС (КФХ/ЕСХН)",
                "intake_quota_tons": 2400,
                "elevator": "Элеватор «Южный Колос» (ст. Павловская, ул. Элеваторная, 14)",
                "gost": "ГОСТ 9353-2016 (влажность ≤ 14.0%, протеин ≥ 12.5%, клейковина ≥ 23%)",
            }
        ),
    ),
    (
        ("пшениц", "wheat"),
        MappingProxyType(
            {
                "crop": "Пшеница (класс не уточнён)",
                "class_clarification_required": True,
                "note": (
                    "Класс пшеницы не указан — сначала уточните класс (3 или 4 класс). "
                    "Внутренние ориентиры НЕ озвучивать в первом звонке."
                ),
                "max_price_with_vat_cpt_rub": 15800,
                "max_price_with_vat_exw_rub": 15200,
                "max_price_no_vat_cpt_rub": 14200,
                "max_price_no_vat_exw_rub": 13700,
                "vat_info": "НДС 10% (УПД) или Без НДС (КФХ/ЕСХН)",
                "intake_quota_tons": 2400,
                "elevator": "Элеватор «Южный Колос» (ст. Павловская, ул. Элеваторная, 14)",
                "gost": (
                    "ГОСТ 9353-2016 (3 кл: протеин ≥ 12.5%, клейковина ≥ 23%; "
                    "4 кл: протеин ≥ 11.5%, клейковина ≥ 18%)"
                ),
            }
        ),
    ),
    (
        ("ячмен", "barley"),
        MappingProxyType(
            {
                "crop": "Ячмень фуражный",
                "max_price_with_vat_cpt_rub": 14000,
                "max_price_with_vat_exw_rub": 13400,
                "max_price_no_vat_cpt_rub": 12800,
                "max_price_no_vat_exw_rub": 12200,
                "vat_info": "НДС 10% или Без НДС",
                "intake_quota_tons": 950,
                "elevator": "Зернотерминал «Дон-Агро» (г. Зерноград, Промышленный проезд, 7)",
                "gost": "ГОСТ 28672-2019 (влажность ≤ 14.5%, натура ≥ 620 г/л)",
            }
        ),
    ),
    (
        ("кукуруз", "corn"),
        MappingProxyType(
            {
                "crop": "Кукуруза кормовая",
                "max_price_with_vat_cpt_rub": 13900,
                "max_price_with_vat_exw_rub": 13300,
                "max_price_no_vat_cpt_rub": 12500,
                "max_price_no_vat_exw_rub": 12000,
                "vat_info": "НДС 10% или Без НДС",
                "intake_quota_tons": 1500,
                "elevator": "Элеватор «Южный Колос» (ст. Павловская, ул. Элеваторная, 14)",
                "gost": "ГОСТ 13634-90 (влажность ≤ 14.0%, приёмка с сушкой до 18%)",
            }
        ),
    ),
    (
        ("подсолнеч", "семечк", "sunflower"),
        MappingProxyType(
            {
                "crop": "Подсолнечник масличный",
                "max_price_with_vat_cpt_rub": 31500,
                "max_price_with_vat_exw_rub": 30600,
                "max_price_no_vat_cpt_rub": 28500,
                "max_price_no_vat_exw_rub": 27700,
                "vat_info": "НДС 10% или Без НДС (премия +0.7% за масличность выше 46%)",
                "intake_quota_tons": 700,
                "elevator": "Элеватор «Черноземье» (г. Лиски, ул. Железнодорожная, 88)",
                "gost": "ГОСТ 22391-2015 (влажность ≤ 7.0%, масличность ≥ 46%)",
            }
        ),
    ),
)

DEFAULT_SLOTS: Final[tuple[str, ...]] = ("10:00", "14:00", "16:30", "18:00")
PREBOOKED_SLOT: Final[str] = "10:00"


def lookup_crop_quotation(crop: str) -> dict[str, Any]:
    low = crop.strip().lower()
    for keywords, entry in _QUOTATIONS_CATALOG:
        if any(kw in low for kw in keywords):
            matched: dict[str, Any] = dict(entry)
            break
    else:
        matched = {
            "crop": crop.strip(),
            "max_price_with_vat_cpt_rub": 15000,
            "max_price_with_vat_exw_rub": 14400,
            "max_price_no_vat_cpt_rub": 13500,
            "max_price_no_vat_exw_rub": 13000,
            "vat_info": "НДС 10% или Без НДС (индивидуальное согласование)",
            "intake_quota_tons": 500,
            "elevator": "Элеватор «Южный Колос» (ст. Павловская)",
            "gost": "По базисным нормам ГОСТ лаборатории элеватора",
        }

    matched["requested_crop"] = crop
    return matched
