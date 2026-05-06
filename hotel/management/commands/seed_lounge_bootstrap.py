from django.core.management.base import BaseCommand

from inventory.models import Consumable, ConsumableCategory, Equipment
from hotel.models import RecommendedItem, Room, RoomCategory, ServicePart

REC_SECTION = RecommendedItem.SECTION_FEATURED
MORE_SECTION = RecommendedItem.SECTION_MORE


class Command(BaseCommand):
    help = "Seed foundational Service Parts, sample inventory, and guest recommendations."

    def handle(self, *args, **options):
        service_parts = [
            dict(
                slug="extra-towels",
                label="Need extra towels",
                description="Pool, spa, turndown, or bathroom refresh quantities.",
                housekeeping_related=True,
            ),
            dict(
                slug="light-maintenance",
                label="Maintenance / bulb issue",
                description="Lighting, plugs, drapes, thermostat calibration.",
                maintenance_related=True,
            ),
            dict(
                slug="toiletries",
                label="Premium toiletries replenish",
                description="Dental kit, shaving kit, lotions curated by concierge.",
                housekeeping_related=True,
            ),
            dict(
                slug="turn-down",
                label="VIP turndown sequence",
                description="Evening presentation, confection, aromatherapy cues.",
                housekeeping_related=True,
            ),
        ]

        for row in service_parts:
            ServicePart.objects.update_or_create(slug=row["slug"], defaults=row)

        consumables = [
            dict(
                name="Signature toilet tissue",
                category="Toilet paper",
                quantity_on_hand=60,
                low_stock_threshold=25,
            ),
            dict(
                name="Professional sanitizer base",
                category="Cleaning products",
                quantity_on_hand=30,
                low_stock_threshold=12,
            ),
            dict(
                name="Pastry kitchen breakfast prep",
                category="Food",
                quantity_on_hand=120,
                low_stock_threshold=40,
            ),
            dict(
                name="Still & sparkling water",
                category="Beverages",
                quantity_on_hand=200,
                low_stock_threshold=60,
            ),
        ]

        for row in consumables:
            category_name = row.pop("category")
            category_obj, _ = ConsumableCategory.objects.get_or_create(name=category_name)
            Consumable.objects.update_or_create(
                name=row["name"],
                defaults={**row, "category": category_obj},
            )

        equipment = [
            dict(
                name="Lobby grand piano",
                asset_tag="EQ-LOBBY-01",
                category="Furniture",
                location="Main lobby",
            ),
            dict(
                name="Rooftop HVAC chiller",
                asset_tag="MECH-RT-02",
                category="Mechanical",
                location="Level 12 plant room",
                status=Equipment.STATUS_MAINTENANCE,
            ),
        ]

        for row in equipment:
            Equipment.objects.update_or_create(asset_tag=row["asset_tag"], defaults=row)

        recommendations = [
            dict(
                title="Velvet hour at the Sky Lounge",
                blurb=(
                    "Golden-hour tasting flights, small plates from our chef, "
                    "and acoustic jazz Thursdays—dress smart-casual, terrace opens at dusk."
                ),
                tag="Evening · Jazz · Rooftop",
                accent="🎷",
                section=REC_SECTION,
                sort_order=1,
                card_image_url="https://images.unsplash.com/photo-1514933651103-005eec06c04b?w=900&q=80&auto=format&fit=crop",
            ),
            dict(
                title="Heritage city walk with LOUNGE HOTEL hosts",
                blurb=(
                    "Two-hour paced stroll through landmark façades with stories you won't "
                    "find in brochures; ends with steaming tea service in our drawing room."
                ),
                tag="Culture · Outdoors",
                accent="🏛",
                section=REC_SECTION,
                sort_order=2,
                card_image_url="https://images.unsplash.com/photo-1469854523086-cc02fe5d8800?w=900&q=80&auto=format&fit=crop",
            ),
            dict(
                title="Sunrise pool deck flow",
                blurb=(
                    "Guided mobility-friendly yoga as the skyline warms—mats chilled towels "
                    "and citrus water included for hotel guests."
                ),
                tag="Morning · Wellness · Pool",
                accent="🌅",
                section=REC_SECTION,
                sort_order=3,
                card_image_url="https://images.unsplash.com/photo-1571896349842-33c89424de2d?w=900&q=80&auto=format&fit=crop",
            ),
            dict(
                title="Thermal circuit & serenity suite",
                blurb=(
                    "Timed aromatherapy sauna, plunge pool rhythm, and a quiet "
                    "lounge herb tea— robe and slippers routed to your room."
                ),
                tag="Spa · Quiet hours",
                accent="♨",
                section=REC_SECTION,
                sort_order=4,
                card_image_url="https://images.unsplash.com/photo-1540555700478-4be289fbecef?w=900&q=80&auto=format&fit=crop",
            ),
            dict(
                title="Chef's counter tasting",
                blurb=(
                    "Nine curated bites with pairing notes seated at our open kitchen "
                    "counter—mention dietary needs when you reserve via concierge."
                ),
                tag="Dining · Reservations",
                accent="✦",
                section=REC_SECTION,
                sort_order=5,
                card_image_url="https://images.unsplash.com/photo-1414235077428-338989a2e8c0?w=900&q=80&auto=format&fit=crop",
            ),
            dict(
                title="Vineyard loop by chauffeured EV",
                blurb=(
                    "Lazy afternoon cellar visit, hillside picnic crate, "
                    "and return sunset drive—timing coordinated with housekeeping."
                ),
                tag="Day trip · Scenic",
                accent="🍇",
                section=REC_SECTION,
                sort_order=6,
                card_image_url="https://images.unsplash.com/photo-1506377295352-b31411a259e7?w=900&q=80&auto=format&fit=crop",
            ),
            dict(
                title="Lobby library microlot coffee flight",
                blurb=(
                    "Friday pour-over series with rotating roasters barista talks "
                    "and pastry pairings beside the hearth."
                ),
                tag="Casual · Indoors",
                accent="☕",
                section=MORE_SECTION,
                sort_order=10,
                card_image_url="https://images.unsplash.com/photo-1497935586351-b67a49e012bf?w=900&q=80&auto=format&fit=crop",
            ),
            dict(
                title="Dream menu: aroma & pillows",
                blurb=(
                    "Borrow a diffuser blend and feather or memory pillows from housekeeping "
                    "— dial front desk anytime before turndown."
                ),
                tag="Room comfort",
                accent="🛏",
                section=MORE_SECTION,
                sort_order=11,
                card_image_url="https://images.unsplash.com/photo-1522771739844-6a9f6d5f14af?w=900&q=80&auto=format&fit=crop",
            ),
            dict(
                title="Flexible late departure",
                blurb=(
                    "Quiet rooms permitting we hold keys until afternoon ask reception "
                    "the evening before—the fee is waved for suite guests midweek."
                ),
                tag="Planning",
                accent="🔑",
                section=MORE_SECTION,
                sort_order=12,
                card_image_url="https://images.unsplash.com/photo-1566073771259-6a8506099945?w=900&q=80&auto=format&fit=crop",
            ),
            dict(
                title="Little Loungers activity pack",
                blurb=(
                    "Sticker maps scavenger hunts and cocoa vouchers for young guests "
                    "pick yours up labeled at the concierge desk."
                ),
                tag="Families · Front desk",
                accent="✨",
                section=MORE_SECTION,
                sort_order=13,
                card_image_url="https://images.unsplash.com/photo-1511895426328-dc8714191309?w=900&q=80&auto=format&fit=crop",
            ),
        ]

        for row in recommendations:
            RecommendedItem.objects.update_or_create(title=row["title"], defaults=row)

        categories = [
            dict(slug="deluxe", name="Deluxe", sort_order=1),
            dict(slug="family", name="Family", sort_order=2),
            dict(slug="suite", name="Suite", sort_order=3),
            dict(slug="studio", name="Studio & accessible", sort_order=4),
        ]
        for row in categories:
            slug = row["slug"]
            RoomCategory.objects.update_or_create(
                slug=slug,
                defaults={k: v for k, v in row.items() if k != "slug"},
            )

        rooms = [
            dict(
                room_number="201",
                title="Harbor King",
                description="Floor-to-ceiling glass, workstation, blackout drapery.",
                price_per_night="485000.00",
                max_guests=2,
                sort_order=1,
                category_slug="deluxe",
                card_image_url="https://images.unsplash.com/photo-1590490360182-c33de0a35b64?w=900&q=80&auto=format&fit=crop",
            ),
            dict(
                room_number="312",
                title="Deluxe Double Queen",
                description="Families and companions—two queens, soaking tub.",
                price_per_night="520000.00",
                max_guests=4,
                sort_order=2,
                category_slug="family",
                card_image_url="https://images.unsplash.com/photo-1595576507558-7697cf581920?w=900&q=80&auto=format&fit=crop",
            ),
            dict(
                room_number="415",
                title="Skyline Suite",
                description="Separate living salon, skyline terrace, concierge pantry.",
                price_per_night="820000.00",
                max_guests=3,
                sort_order=3,
                category_slug="suite",
                card_image_url="https://images.unsplash.com/photo-1582719478250-c89cae4dc85b?w=900&q=80&auto=format&fit=crop",
            ),
            dict(
                room_number="108",
                title="Courtyard Accessible Queen",
                description="Mobility-friendly shower, courtyard garden outlook.",
                price_per_night="395000.00",
                max_guests=2,
                sort_order=4,
                category_slug="studio",
                card_image_url="https://images.unsplash.com/photo-1631049307264-da0ec9d70304?w=900&q=80&auto=format&fit=crop",
            ),
            dict(
                room_number="075",
                title="Garden Studio",
                description="Ground-floor serenity with kitchenette, private patio herbs.",
                price_per_night="315000.00",
                max_guests=2,
                sort_order=5,
                category_slug="studio",
                card_image_url="https://images.unsplash.com/photo-1522708322970-e24eba07d394?w=900&q=80&auto=format&fit=crop",
            ),
            dict(
                room_number="220",
                title="Executive Twin",
                description="Matched twins, ergonomics-ready desk and skyline glimpses.",
                price_per_night="425000.00",
                max_guests=2,
                sort_order=6,
                category_slug="deluxe",
                card_image_url="https://images.unsplash.com/photo-1566663103079-dcbfd028fb37?w=900&q=80&auto=format&fit=crop",
            ),
            dict(
                room_number="505",
                title="Family Bunk Retreat",
                description="Kid bunk nook, parental king chamber, playful reading corner.",
                price_per_night="550000.00",
                max_guests=5,
                sort_order=7,
                category_slug="family",
                card_image_url="https://images.unsplash.com/photo-1555851171-9e84a2b14ccd?w=900&q=80&auto=format&fit=crop",
            ),
            dict(
                room_number="902",
                title="Penthouse Observatory",
                description="Keyed elevator landing, telescope lounge, perimeter terrace.",
                price_per_night="1320000.00",
                max_guests=4,
                sort_order=8,
                category_slug="suite",
                card_image_url="https://images.unsplash.com/photo-1512917774080-9991f1c4c750?w=900&q=80&auto=format&fit=crop",
            ),
        ]

        for row in rooms:
            cslug = row.pop("category_slug")
            cat = RoomCategory.objects.get(slug=cslug)
            row["category"] = cat
            Room.objects.update_or_create(room_number=row["room_number"], defaults=row)

        self.stdout.write(self.style.SUCCESS("LOUNGE HOTEL bootstrap data ready."))
