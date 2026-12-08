"""
PoGO 0.29 RPC protocol: field-number map + message builders.

Field numbers/enum values are the canonical community POGOProtos values for
this era. They are kept as NAMED CONSTANTS in one place so that if the real
client's logged layout (see rpc.py request dumps) ever disagrees, it's a
one-line fix. The request side is parsed generically (pb.decode), so only the
RESPONSE builders below depend on these numbers being right.
"""
import hmac
import os
import struct
import time
import pb
import colortags
import settings as _cfg

# ----------------------------------------------------------- RequestEnvelope
# (request side — VERIFIED against the real 0.29 client's raw envelope dump:
#  #1 status_code, #3 request_id, #4 requests, #6 signature(ignored),
#  #10 auth_info, #12 ms_since_last_locationfix. Note these differ from the
#  commonly-documented POGOProtos numbers — this build uses 3/4, not 2/3.)
RE_STATUS_CODE = 1
RE_REQUEST_ID = 3
RE_REQUESTS = 4          # repeated Request
RE_LATITUDE = 7
RE_LONGITUDE = 8
RE_ACCURACY = 9
RE_AUTH_INFO = 10
RE_AUTH_TICKET = 11
RE_UNKNOWN6 = 6          # repeated platform request (signature; shop-screen poll)
PLAT_SHOP = 5            # platform request_type 5 = "list IAP items" (Shop open)
PLAT_BUY = 2             # platform request_type 2 = buy an item (payload {item_id=1})

# Request { request_type = 1 (enum), request_message = 2 (bytes) }
REQ_TYPE = 1
REQ_MESSAGE = 2

# ---------------------------------------------------------- ResponseEnvelope
RESP_STATUS_CODE = 1
RESP_REQUEST_ID = 2
RESP_API_URL = 3         # == Niantic internal "assigned_host"
RESP_ERROR = 4           # == "debug_message"
RESP_UNKNOWN6 = 6        # repeated platform response (shop data)
RESP_AUTH_TICKET = 7
RESP_RETURNS = 100       # repeated bytes, positional with requests

# ResponseEnvelope.status_code values
STATUS_OK = 2            # request handled, returns[] valid
STATUS_REDIRECT = 53     # client must re-send to api_url
STATUS_INVALID_AUTH = 102  # token/ticket not ours or expired: client signs in again

# AuthInfo { provider=1 string, token=2 {contents=1 string, unknown2=2 int} }
AI_PROVIDER = 1
AI_TOKEN = 2
AI_TOKEN_CONTENTS = 1

# AuthTicket { start=1 bytes, expire_timestamp_ms=2 uint64, end=3 bytes }
AT_START = 1
AT_EXPIRE = 2
AT_END = 3
_AT_MAGIC = b"U:"        # we stash the username in AuthTicket.start so it
                         # survives the client switching from token to ticket

# ------------------------------------------------------------- RequestType
# Only the ones we are confident about; everything else is logged numerically
# and answered with an empty response. The live client will reveal any others.
class RT:
    METHOD_UNSET = 0
    GET_PLAYER = 2
    GET_INVENTORY = 4
    DOWNLOAD_SETTINGS = 5
    DOWNLOAD_ITEM_TEMPLATES = 6
    DOWNLOAD_REMOTE_CONFIG_VERSION = 7
    FORT_SEARCH = 101
    ENCOUNTER = 102
    CATCH_POKEMON = 103
    FORT_DETAILS = 104
    FORT_DEPLOY_POKEMON = 110
    RELEASE_POKEMON = 112
    START_GYM_BATTLE = 135
    ATTACK_GYM = 136
    COLLECT_DAILY_DEFENDER_BONUS = 146     # the shield in the Shop: coins+stardust
                                           # for every gym you're defending, once a
                                           # day (VERIFIED = 146 in POGOProtos)
    EVOLVE_POKEMON = 125
    UPGRADE_POKEMON = 147
    SET_FAVORITE_POKEMON = 148
    NICKNAME_POKEMON = 149
    GET_HATCHED_EGGS = 126
    LEVEL_UP_REWARDS = 128
    CHECK_AWARDED_BADGES = 129
    GET_GYM_DETAILS = 134
    USE_ITEM_POTION = 113
    USE_ITEM_EGG_INCUBATOR = 140
    USE_ITEM_CAPTURE = 114
    USE_ITEM_XP_BOOST = 139
    USE_INCENSE = 141
    GET_INCENSE_POKEMON = 142
    ADD_FORT_MODIFIER = 144
    ENCOUNTER_TUTORIAL_COMPLETE = 127      # the first-starter catch in onboarding
                                           # (VERIFIED from the live iOS log: the
                                           # client sends #127 here, NOT 163)
    GET_SUGGESTED_CODENAMES = 401
    CHECK_CODENAME_AVAILABLE = 402
    CLAIM_CODENAME = 403                    # NAME_SELECTION step
    SET_AVATAR = 404
    SET_PLAYER_TEAM = 405
    MARK_TUTORIAL_COMPLETE = 406
    USE_ITEM_REVIVE = 116
    RECYCLE_INVENTORY_ITEM = 137
    GET_MAP_OBJECTS = 106
    GET_PLAYER_PROFILE = 121
    GET_ASSET_DIGEST = 300
    GET_DOWNLOAD_URLS = 301
    SFIDA_ACTION_LOG = 801   # per POGOProtos; in this 0.29 build it fires when the
                             # in-game Journal is opened (see rpc.py handler)
    # 0.35 ONLY. Sent in EVERY request batch by the 0.35 client (measured on a
    # real device 2026-08-30); the 0.29 client never sends it. It is the captcha
    # gate Niantic added in the Aug-2016 anti-cheat wave -- answering it with
    # show_challenge=false is what tells the client "no captcha, carry on".
    CHECK_CHALLENGE = 600
    SET_CONTACT_SETTINGS = 151
    # The rest of the 0.29 client's Method enum (read from its metadata with
    # tools/metadata_fields.py Method). None of these is reachable from the
    # 2016 UI -- trading, the item/gem store (the Shop goes through platform
    # requests instead), debug and Go Plus calls. INCENSE_/DISK_ENCOUNTER do fire
    # now: GET_INCENSE_POKEMON and a lured stop's ActivePokemon hand the client
    # Pokemon it opens with them. Named here so a surprise shows up readably.
    PLAYER_UPDATE = 1
    ITEM_USE = 105
    FORT_RECALL_POKEMON = 111
    USE_ITEM_FLEE = 115
    TRADE_SEARCH = 117
    TRADE_OFFER = 118
    TRADE_RESPONSE = 119
    TRADE_RESULT = 120
    GET_ITEM_PACK = 122
    BUY_ITEM_PACK = 123
    BUY_GEM_PACK = 124
    USE_ITEM_GYM = 133
    COLLECT_DAILY_BONUS = 138
    INCENSE_ENCOUNTER = 143
    DISK_ENCOUNTER = 145
    EQUIP_BADGE = 150
    LOAD_SPAWN_POINTS = 500
    ECHO = 666
    DEBUG_UPDATE_INVENTORY = 700
    DEBUG_DELETE_PLAYER = 701
    SFIDA_REGISTRATION = 800
    SFIDA_CERTIFICATION = 802
    SFIDA_UPDATE = 803
    SFIDA_ACTION = 804
    SFIDA_DOWSER = 805
    SFIDA_CAPTURE = 806

NAME = {v: k for k, v in vars(RT).items() if not k.startswith("_")}
def rt_name(n): return NAME.get(n, f"UNKNOWN_{n}")

# ----------------------------------------------------------------- PlayerData
# (VERIFIED against POGOProtos PlayerData.proto — field numbers are NOT
#  sequential; tutorial_state=7 is what makes the client skip new-user onboarding)
PD_CREATION_MS = 1
PD_USERNAME = 2
PD_TEAM = 5
PD_TUTORIAL = 7          # repeated enum (packed)  <-- was 4; the key fix
PD_AVATAR = 8
PD_MAX_POKEMON = 9
PD_MAX_ITEMS = 10
PD_DAILY_BONUS = 11
PD_CONTACT = 13
PD_CURRENCIES = 14

# GetPlayerResponse { success=1 bool, player_data=2 PlayerData }
GP_SUCCESS = 1
GP_PLAYER_DATA = 2

# TutorialCompletion (from the client): 0=LEGAL_SCREEN, 1=AVATAR_SELECTION,
# 2=ACCOUNT_CREATION, 3=POKEMON_CAPTURE, 4=NAME_SELECTION, 5=POKEMON_BERRY,
# 6=USE_ITEM, 7=FIRST_TIME_EXPERIENCE_COMPLETE, 8=POKESTOP_TUTORIAL, 9=GYM_TUTORIAL.
# Marking them all done is what makes the client skip onboarding and open the map.
TUTORIAL_COMPLETE = [0, 1, 2, 3, 4, 5, 6, 7]
TUT_AVATAR_SELECTION = 1


def tutorial_state():
    """The onboarding steps the trainer has finished. With run_tutorial off (or an
    existing account) this is the full [0..7], so the client goes straight to the
    map -- the proven behaviour. A brand-new trainer with run_tutorial on starts
    empty and the client walks them through onboarding, each step persisted as the
    client reports it via MARK_TUTORIAL_COMPLETE."""
    try:
        import world
        return world.tutorial_steps()
    except Exception:
        return list(TUTORIAL_COMPLETE)


# TeamColor: 0=NEUTRAL, 1=BLUE(Mystic), 2=RED(Valor), 3=YELLOW(Instinct).
# Must be non-zero or the client refuses Gym interaction ("join a team first").
def _team():
    return _cfg.get("gyms", "team", env="TEAM", cast=int)


def _player_team():
    """The team to report in PlayerData. The trainer's chosen team if they have
    one; otherwise 0 -- which is what makes the client run the team-selection
    screen at level 5 -- unless auto-assign is on (gyms.let_players_choose off),
    in which case everyone gets the gyms.team default and the screen never shows.
    (build_player_data used to always send the default, so the choice screen never
    appeared and 'pick your team' never worked.)"""
    try:
        import world
        raw = int(world.current().TEAM or 0)
    except Exception:
        raw = 0
    if raw:
        return raw
    try:
        if _cfg.get("gyms", "let_players_choose", cast=bool):
            return 0
    except Exception:
        pass
    return _team()


# PlayerAvatarProto, straight out of the client's metadata. Field 8 is NOT the
# "gender" flag it was long assumed to be -- it is PlayerAvatarType, and it was
# being sent as 0 = PLAYER_AVATAR_UNSET on every response.
AV_SLOTS = (("skin", 2), ("hair", 3), ("shirt", 4), ("pants", 5), ("hat", 6),
            ("shoes", 7), ("gender", 8), ("eyes", 9), ("backpack", 10))
PLAYER_AVATAR_MALE, PLAYER_AVATAR_FEMALE = 1, 2


def avatar_look():
    """{slot: index} for the trainer -- what they picked in game if they ever
    did, otherwise the settings.json defaults."""
    try:
        import world
        saved = world.avatar()
    except Exception:
        saved = {}
    look = {}
    for name, _fld in AV_SLOTS:
        val = saved.get(name)
        if val is None:
            val = _cfg.get("avatar", name, cast=int)
        look[name] = max(0, int(val))
    # An unset avatar type leaves the client with no body to dress.
    if look["gender"] not in (PLAYER_AVATAR_MALE, PLAYER_AVATAR_FEMALE):
        look["gender"] = PLAYER_AVATAR_MALE
    return look


def build_player_avatar(saved=None) -> bytes:
    """The trainer's look.

    Once a trainer has saved a look (SET_AVATAR), it is sent back EXACTLY as the
    client sent it -- every slot, field 8 included, with slots the client left
    out (proto3 drops zeros) sent as 0. Sending a fixed look here is what made
    customisation "not work": the client applied the new outfit, then the next
    GET_PLAYER put the old one back. Field 8 is the trap: 0.29 calls it
    PlayerAvatarType (1 = MALE) but 0.35 treats 0 = male, 1 = female -- which is
    why substituting our own value once turned a trainer into a girl. Echoing
    the client's own value is right for whichever client sent it.

    Trainers who never customised keep the original known-good look (type 0).
    `saved` is ANOTHER trainer's look (a gym defender's owner); None = this trainer.
    """
    if saved is None:
        try:
            import world
            saved = world.avatar()
        except Exception:
            saved = {}
    if saved:
        w = pb.Writer()
        for name, fld in AV_SLOTS:
            w.uint(fld, max(0, int(saved.get(name, 0) or 0)))
        return w.to_bytes()
    return (pb.Writer()
            .uint(2, 1)   # skin
            .uint(3, 1)   # hair
            .uint(4, 1)   # shirt
            .uint(5, 1)   # pants
            .uint(6, 0)   # hat
            .uint(7, 1)   # shoes
            .uint(8, 0)   # avatar type: UNSET, deliberately
            .uint(9, 1)   # eyes
            .uint(10, 1)  # backpack
            .to_bytes())


def build_currency(name: str, amount: int) -> bytes:
    return pb.Writer().string(1, name).int_(2, amount).to_bytes()


def _coins():
    try:
        import world
        return world.COINS
    except Exception:
        return 0


def _stardust():
    """Stardust reaches the client ONLY through PlayerData.currencies -- the
    client's PlayerCurrencyProto has a single field, Gems, and no stardust at all,
    so the inventory route never worked. This used to be hardcoded to 5000, which
    is why the number never moved no matter what was earned or spent."""
    try:
        import world
        return world.STARDUST
    except Exception:
        return 0


def _storage():
    """(max_pokemon, max_items) -- raised by buying upgrades in the World Manager."""
    try:
        import world
        return world.MAX_POKEMON, world.MAX_ITEMS
    except Exception:
        return 250, 350


def _created_ms() -> int:
    try:
        import world
        return world.created_ms()
    except Exception:
        return int(time.time() * 1000)


def player_name(username):
    """The trainer's name EXACTLY as PlayerData sends it: the codename claimed in
    onboarding (else the login name), coloured. The battle client finds its own side by
    comparing a participant's name with this, so every place that names the player in a
    battle must send this same string -- a plain name next to a coloured PlayerData name
    left gym battles stuck on the intro, never starting."""
    name = username
    try:
        import world
        name = world.codename() or username
    except Exception:
        pass
    if _re.match(r"^ws[0-9a-f]{8}$", name or "", _re.I):
        name = "Trainer"            # a website storage handle is never shown
    return colortags.trainer(name or "Trainer")


def build_player_data(username: str) -> bytes:
    w = (pb.Writer()
         .uint(PD_CREATION_MS, _created_ms())         # fixed start date
         .string(PD_USERNAME, player_name(username))
         .uint(PD_TEAM, _player_team())              # 0 until chosen -> team screen
         .packed_varints(PD_TUTORIAL, tutorial_state())
         .message(PD_AVATAR, build_player_avatar())
         .uint(PD_MAX_POKEMON, _storage()[0])
         .uint(PD_MAX_ITEMS, _storage()[1])
         .message(PD_CURRENCIES, build_currency("POKECOIN", _coins()))
         .message(PD_CURRENCIES, build_currency("STARDUST", _stardust())))
    # The Shop's defender-bonus SHIELD is greyed out until PlayerData.daily_bonus
    # says a collection is due -- without this the shield never lights up and the
    # client never sends COLLECT_DAILY_DEFENDER_BONUS, so the bonus looks broken.
    w.message(PD_DAILY_BONUS, build_daily_bonus())
    return w.to_bytes()


def build_daily_bonus() -> bytes:
    """DailyBonus { next_collected_timestamp_ms=1,
    next_defender_bonus_collect_timestamp_ms=2 }. The client greys the Shop shield
    until the field-2 timestamp, so reporting when our 21-hour cooldown next
    elapses is what makes the shield tappable (a past time = collect now; a future
    one shows the countdown). The server still has the final say on the payout."""
    import world
    try:
        nxt = world.defender_bonus_next_ms()
    except Exception:
        nxt = 0
    return pb.Writer().int_(2, int(nxt)).to_bytes()


def build_set_contact_settings_response(username: str) -> bytes:
    """SetContactSettingsOutProto { status=1, player=2 PlayerData } (tags read
    from the 0.29 metadata). The email/push toggles mean nothing offline, so we
    just say SUCCESS -- but the player MUST come back too, or the client would
    swap its PlayerData for an empty one."""
    return (pb.Writer()
            .uint(1, 1)                                   # SUCCESS
            .message(2, build_player_data(username))
            .to_bytes())


def build_get_player_response(username: str) -> bytes:
    return (pb.Writer()
            .bool_(GP_SUCCESS, True)
            .message(GP_PLAYER_DATA, build_player_data(username))
            .to_bytes())


# ------------------------------------------------------------- GET_INVENTORY
# (VERIFIED field numbers, POGOProtos 2016 layout:
#  GetInventoryResponse{success=1, inventory_delta=2}
#  InventoryDelta{original_ts=1, new_ts=2, inventory_items=3}
#  InventoryItem{modified_ts=1, deleted_item_key=2, inventory_item_data=3}
#  InventoryItemData{pokemon_data=1, item=2, pokedex_entry=3, player_stats=4, ...}
#  Item{item_id=1, count=2, unseen=3}   PlayerStats{level=1, xp=2, prev=3, next=4})
# Returning a real (non-empty) inventory clears the client's perpetual "syncing"
# spinner, which otherwise suppresses the live map (Pokemon/PokeStops).
ITEM_POKE_BALL = 1
ITEM_GREAT_BALL = 2
ITEM_POTION = 101
ITEM_REVIVE = 201
ITEM_ULTRA_BALL = 3
ITEM_RAZZ_BERRY = 701
ITEM_SUPER_POTION = 102
ITEM_LUCKY_EGG = 301
ITEM_INCENSE = 401
ITEM_LURE = 501
ITEM_INCUBATOR = 902     # ITEM_INCUBATOR_BASIC (3 uses). 901 is the UNLIMITED one,
                         # which every trainer already has exactly one of.


def build_player_stats(level=None, xp=None) -> bytes:
    # PlayerStatsProto, field numbers read out of the client itself:
    #   Level=1, Experience=2, PrevLevelExp=3, NextLevelExp=4, KmWalked=5 float,
    #   NumPokemonEncountered=6, NumUniquePokedexEntries=7, NumPokemonCaptured=8,
    #   NumEvolutions=9, PokeStopVisits=10, NumberOfPokeballThrown=11,
    #   NumEggsHatched=12, BigMagikarpCaught=13, NumBattleAttackWon=14,
    #   NumBattleAttackTotal=15, NumBattleDefendedWon=16, NumBattleTrainingWon=17,
    #   NumBattleTrainingTotal=18, PrestigeRaisedTotal=19, PrestigeDroppedTotal=20,
    #   NumPokemonDeployed=21, NumPokemonCaughtByType=22, SmallRattataCaught=23.
    # 22 is a repeated field of uncertain ordering, and nothing we show depends
    # on it (the Medals page reads the badges we send in GET_PLAYER_PROFILE), so
    # it is deliberately left out rather than guessed at.
    # prev/next come from the REAL XP table (game master PlayerLevelSettings) --
    # the old code sent 0 and xp*2, so the client's level ring was nonsense.
    import world
    if level is None or xp is None:
        level, xp = world.LEVEL, world.XP
    prev, nxt = world.level_bounds(xp)
    st = world.STATS
    return (pb.Writer()
            .int_(1, level)
            .int_(2, xp)
            .int_(3, prev)
            .int_(4, nxt)
            .float_(5, float(st.get("km_walked", 0.0)))
            .int_(6, st.get("pokemons_encountered", 0))
            .int_(7, st.get("unique_pokedex_entries", 0))
            .int_(8, st.get("pokemons_captured", 0))
            .int_(9, st.get("evolutions", 0))
            .int_(10, st.get("poke_stop_visits", 0))
            .int_(11, st.get("pokeballs_thrown", 0))
            .int_(12, st.get("eggs_hatched", 0))
            .int_(13, st.get("big_magikarp", 0))
            .int_(14, st.get("battle_attack_won", 0))
            .int_(15, st.get("battle_attack_total", 0))
            .int_(16, st.get("battle_defended_won", 0))
            .int_(17, st.get("battle_training_won", 0))
            .int_(18, st.get("battle_training_total", 0))
            .int_(21, st.get("pokemon_deployed", 0))
            .int_(23, st.get("small_rattata", 0))
            .to_bytes())


def build_bag_item(item_id, count) -> bytes:
    return pb.Writer().uint(1, item_id).int_(2, count).to_bytes()


def _inventory_item(data_field, body, now=None) -> bytes:
    """InventoryItemProto { ModifiedTimestamp=1, DeletedItemKey=2, Item=3 }.
    `now` is passed in so every item shares the delta's NewTimestamp -- items used
    to be stamped later than the delta they arrived in, which is backwards."""
    data = pb.Writer().message(data_field, body).to_bytes()   # InventoryItemData
    return (pb.Writer()
            .int_(1, int(now if now is not None else time.time() * 1000))
            .message(3, data)                                 # inventory_item_data
            .to_bytes())


def _deleted_pokemon(uid, now) -> bytes:
    """An inventory entry that tells the client to REMOVE a Pokemon.

    DeletedItemKey is a HoloInventoryKeyProto, whose pokemon_id (field 1) is a
    plain fixed64 -- NOT a nested message. It used to be sent wrapped in one, which
    the client skips as an unknown field, so the key named Pokemon 0 and nothing
    was ever removed: transfers only vanished because the client removes those
    itself, and a Pokemon the SERVER retired (e.g. given a new id) stayed on screen
    as a duplicate. The delta is additive, so leaving the key out means "no change"."""
    key = pb.Writer().fixed64(1, int(uid)).to_bytes()
    return (pb.Writer()
            .int_(1, int(now))
            .message(2, key)                                  # DeletedItemKey
            .to_bytes())


def parse_get_inventory(msg) -> int:
    """GetInventoryProto { timestamp_millis=1, item_been_seen=2 } -- the
    new_timestamp of the last delta the client applied (0 on a cold start)."""
    try:
        return pb.get(pb.decode(msg), 1, pb.WT_VARINT) or 0
    except Exception:
        return 0


def build_get_inventory_response(since_ms=0) -> bytes:
    # Built from the LIVE bag/caught state (world.py) rather than a hardcoded list,
    # so items awarded by spinning a PokeStop and Pokemon you catch actually show up.
    #
    # since_ms is echoed back as InventoryDelta.original_timestamp. The client
    # has two paths -- FullInventoryUpdateEventArgs when original_timestamp is 0
    # (a reload: it just replaces its cache) and InventoryUpdateEventArgs for a
    # real delta. We used to always leave it 0, so EVERY poll was a "full reload"
    # and the client never compared old vs new player_stats -- which is where the
    # mid-play level-up screen is triggered (PlayerService.leveledUp ->
    # RequestLevelUpRewards). Echoing the client's own timestamp makes each poll
    # an incremental update against the cache it already holds.
    import world
    now = int(time.time() * 1000)
    level, xp = world.stats()
    items = [_inventory_item(4, build_player_stats(level, xp), now)]  # player_stats
    # Every item the trainer has EVER held, zeros included. Since polls became
    # deltas the client keeps its cached counts, so an item used up to 0 (or an
    # incubator moved out of the bag) must be sent as count 0 or its old number
    # stays on screen. Real 2016 servers sent zero-count items the same way.
    _held = set()
    for iid, cnt in world.bag_items(include_empty=True):
        items.append(_inventory_item(2, build_bag_item(iid, cnt), now))
        _held.add(int(iid))
    import shop as _shop                          # the shiny items' display-only Items:
    for iid in _shop.DISPLAY_ITEMS:               # always 0, so none lingers in the bag
        if iid not in _held:
            items.append(_inventory_item(2, build_bag_item(iid, 0), now))
    # Incubators live in world.INCUBATORS (the egg_incubators list is what eggs
    # go into), but the BAG screen reads ordinary item entries -- real 2016
    # inventories carried both. So mirror each type's count here as well.
    _owned = world.incubators()
    for iid in world.INCUBATOR_ITEMS:
        n = sum(1 for _i in _owned if int(_i.get("item", 901)) == iid)
        items.append(_inventory_item(2, build_bag_item(iid, n), now))
    for c in world.caught():
        items.append(_inventory_item(1, build_pokemon_data(          # pokemon_data
            c["pokemon_id"], c["uid"], c["cp"], extra=c), now))
    for fam, n in sorted(world.CANDY.items()):                       # pokemon_family
        if n > 0:
            items.append(_inventory_item(
                10, pb.Writer().uint(1, fam).int_(2, n).to_bytes(), now))
    _act = world.client_applied_items()
    if _act:                                                         # applied_items
        _aw = pb.Writer()
        for _a in _act:
            _aw.message(4, _applied_item(_a))      # AppliedItemsProto.Item = 4
        items.append(_inventory_item(8, _aw.to_bytes(), now))
    for _e in world.eggs():                                          # eggs
        items.append(_inventory_item(1, build_egg_data(_e), now))
    _incs = world.incubators()
    if _incs:                                                        # egg_incubators
        _iw = pb.Writer()
        for _i in _incs:
            _iw.message(1, build_incubator(_i))
        items.append(_inventory_item(9, _iw.to_bytes(), now))
    # pokedex_entry -- one for EVERY species, not just the ones seen. The client
    # builds the Pokedex screen from these entries, so sending only what the
    # trainer had met showed a Pokedex with 23 slots in it instead of 151 with
    # silhouettes for the rest. Unmet species go out as seen=0/caught=0, which
    # is what an unseen entry means, so this adds slots without claiming any of
    # them have been found.
    _seen_counts = {int(_p): (_s, _c) for _p, _s, _c in world.pokedex()}
    for _pid in list(range(KANTO_MIN, KANTO_MAX + 1)) + list(_gen2_have()):
        _seen, _caught = _seen_counts.get(_pid, (0, 0))
        items.append(_inventory_item(3, pb.Writer()
                                     .uint(1, _pid).int_(2, _seen)
                                     .int_(3, _caught).to_bytes(), now))
    # Transferred/evolved Pokemon: tell the client they are GONE.
    alive = {int(c["uid"]) for c in world.caught()}
    for uid, _ts in world.recent_deletions():
        if uid in alive:            # belt and braces: never delete a live Pokemon
            continue
        items.append(_deleted_pokemon(uid, now))
    # NOTE: no player_currency item here. InventoryItemData.player_currency is a
    # PlayerCurrencyProto, whose only field is Gems -- putting stardust in it just
    # set gems to the stardust value. Stardust goes out via PlayerData.currencies.
    delta = pb.Writer()
    if since_ms > 0:
        delta.int_(1, int(since_ms))                          # original_timestamp_ms
    delta.int_(2, now)                                        # new_timestamp_ms
    for it in items:
        delta.message(3, it)                                  # inventory_items
    return (pb.Writer()
            .bool_(1, True)                                   # success
            .message(2, delta.to_bytes())                     # inventory_delta
            .to_bytes())


# Asset/template versions we pin the world to. Returning matching timestamps in
# DOWNLOAD_REMOTE_CONFIG_VERSION and the digest/settings responses keeps the
# client from looping on downloads it can't complete.
ASSET_TS = 1_470_600_000_000        # both must be NON-zero or config-version fails
                                    # (bump this to force the client to re-fetch the
                                    #  asset digest after we change bundle entries;
                                    #  bumped when we swapped the fake egg for the real
                                    #  151-bundle digest w/ genuine keys, 2026-08-02)
TEMPLATES_TS = 1_475_500_000_000    # bumped 2026-09-25 (2nd): the phone had cached 1_474_500 WITHOUT
                                    # ITEM_INCENSE_SPICY (154,314 bytes vs 154,358 now), so tapping
                                    # Shiny Incense -> Use did nothing. ANY template change needs a bump.
                                    # (was 1_474_500_000_000: + ITEM_INCENSE_SPICY (Shiny Incense).
                                    # (was 1_474_400_000_000, bumped 2026-09-24: the game master now carries
                                    # our custom medals' BadgeSettings (CUSTOM_BADGES).
                                    # (was 1_474_300_000_000, bumped 2026-08-16: swapped our home-CONVERTED
                                    # master for the AUTHENTIC 2016 game_master (the
                                    # converter differed on 278 templates incl.
                                    # camera_encounterintro + BATTLE_SETTINGS, which
                                    # broke the catch/encounter animation). Bumping
                                    # forces the client to re-download it.
                                    # (was 1_473_300_000_000.) This constant OVERRIDES
                                    # the timestamp baked into game_master.bin, so
                                    # bumping only the converter changes nothing and
                                    # the client silently keeps its cached copy.
                                    # 1_473_100_000_000 was the flattened
                                    # camera_encounterintro (instant encounter).
                                    # Previously 1_473_000_000_000 for the 832-template master (Camera +
                                    # MoveSequence restored). Without a bump the client never
                                    # sends DOWNLOAD_ITEM_TEMPLATES at all -- it just keeps using
                                    # its cached copy, so a rebuilt game_master.bin has no effect.
                                    # (2026-08-02 bump was for the stale-templates/no-Pokemon fix.)
                                    # build_download_item_templates_response OVERRIDES the bin's
                                    # baked timestamp_ms with this, so the two always agree.
SETTINGS_HASH = "pogoprivserver02"   # bumped when GlobalSettings field numbers were
                                     # fixed -> forces the client to re-read settings
                                     # instead of reusing the cached (broken) ones


def build_asset_digest_entry(asset_id, bundle_name, version=1, checksum=0,
                             size=1, key=b"") -> bytes:
    # AssetDigestEntry { asset_id=1, bundle_name=2, version=3 int64,
    #   checksum=4 fixed32, size=5 int32, key=6 bytes }
    w = (pb.Writer()
         .string(1, asset_id)
         .string(2, bundle_name)
         .uint(3, version)
         .fixed32(4, checksum)
         .int_(5, size))
    if key:
        w.bytes_(6, key)                    # empty key -> (test) no decryption
    return w.to_bytes()


# --- real 2016 CDN bundles (encrypted) + their genuine digest, served for download ---
# assets/ holds the encrypted pm#### bundles AND the shipped `asset_digest`
# (the real GetAssetDigestResponse). We serve the encrypted bytes verbatim and
# hand the client the REAL per-bundle key/checksum/version/size from that digest,
# so the client's own DecodeAndroid decrypts + CRC-validates each bundle.
_HERE = os.path.dirname(os.path.abspath(__file__))
ASSETS_DIR = os.path.join(_HERE, "assets")

# Unity AssetBundles are PLATFORM-SPECIFIC: assets/ holds the Android builds
# (UnityFS target_platform=13) and assets_ios/ the iOS ones (target_platform=9).
# Hand an iPhone the Android bundles and it downloads them, fails to load them,
# and renders the outline with no model -- measured 2026-08-14, and the reason
# this split exists. The two sets have DISJOINT asset_ids (0 of 151 overlap) and
# their own asset_digest with its own per-bundle keys, sizes and timestamp, so a
# digest and its bundles must always be used as a pair.
ASSETS_DIR_IOS = os.path.join(_HERE, "assets_ios")

# What the client puts in field 1 of GetAssetDigestMessage /
# DownloadRemoteConfigVersionMessage. Confirmed live against 0.29 rather than
# taken from POGOProtos (which disagrees with this build elsewhere).
PLATFORM_IOS = 1
PLATFORM_ANDROID = 2


def parse_platform(msg: bytes) -> str:
    """'ios' or 'android' from a request that carries a Platform field.

    Anything unrecognised falls back to android -- that is the set the server
    shipped with, so an unknown client behaves exactly as it did before.
    """
    try:
        v = pb.get(pb.decode(msg), 1, pb.WT_VARINT)
    except Exception:
        return "android"
    return "ios" if v == PLATFORM_IOS else "android"


# DownloadRemoteConfigVersionMessage field 5 carries the app version as an int:
# 0.29 sends 2900, 0.35 sends 3500. This is the ONLY place either client states
# its version before the boot handshake completes, so it is what we key
# version-specific behaviour off. Unknown/absent -> 2900, because that is the
# build the server was written against and the one the iOS client is pinned to.
CLIENT_VERSION_DEFAULT = 2900


def build_check_challenge_response() -> bytes:
    """CheckChallengeResponse { bool show_challenge = 1; string challenge_url = 2 }

    We never challenge anyone, so show_challenge is false and the url is empty.
    An EMPTY response also happens to satisfy this build (proto3 defaults both
    fields to exactly this), but sending it explicitly means the client is
    answered rather than merely not-contradicted, and it shows up in the log.
    """
    return pb.Writer().int_(1, 0).to_bytes()


def parse_client_version(msg: bytes) -> int:
    """App version as an int (2900 = 0.29.0, 3500 = 0.35.0) from a request that
    carries it. Falls back to CLIENT_VERSION_DEFAULT so an unrecognised client
    behaves exactly as every client did before this function existed."""
    try:
        v = pb.get(pb.decode(msg), 5, pb.WT_VARINT)
    except Exception:
        return CLIENT_VERSION_DEFAULT
    return v if isinstance(v, int) and v > 0 else CLIENT_VERSION_DEFAULT


def assets_dir(platform="android"):
    """Bundle directory for a platform, falling back to android if the iOS set
    isn't installed (so a half-populated tree degrades to the old behaviour)."""
    if platform == "ios" and os.path.isdir(ASSETS_DIR_IOS):
        return ASSETS_DIR_IOS
    return ASSETS_DIR

# Photos for your PokeStops/Gyms: drop image files here and reference them by
# filename in the World Manager. Lives next to the .exe so it's easy to find.
import datadir
PHOTO_DIR = datadir.path("photos")
try:
    os.makedirs(PHOTO_DIR, exist_ok=True)
except OSError:
    pass

# PLAIN_ASSETS=1 (default): serve the PRE-DECRYPTED bundles from assets_plain/ with
# an EMPTY digest key (tells the client "no decryption needed") and a checksum we
# compute ourselves. The encrypted path provably reaches the device intact (43
# bundles cached on-device, byte-identical to ours) yet no model ever renders, so
# the failure is in the client's decrypt/validate step -- this takes both out of
# the picture. PLAIN_ASSETS=0 restores the encrypted bundles + genuine keys.
# DISPROVEN 2026-08-02: served pm0142 decrypted with an empty key; the client
# downloaded it and REFUSED TO CACHE IT (0 plain bundles on device afterwards),
# i.e. it always runs DecodeAndroid and rejects anything that isn't the encrypted
# [ver|IV|ct|HMAC] container. Encrypted is the only format it accepts -- default OFF.
PLAIN_ASSETS = os.environ.get("PLAIN_ASSETS", "0") == "1"
# CRC_FIX=1 (default): advertise CRC32(decrypted bundle) as the digest checksum
# instead of the genuine (unidentified-algorithm) value. Set 0 to pass through.
CRC_FIX = os.environ.get("CRC_FIX", "0") == "1"   # 1 = advertise CRC32(decrypted)
PLAIN_DIR = os.path.join(_HERE, "assets_plain")
_PLAIN_MANIFEST = None
_REAL_DIGEST = {}          # platform -> {bundle_name: entry}


def _plain_manifest():
    """{bundle_name: {size, crc32}} for the pre-decrypted bundles, or {}."""
    global _PLAIN_MANIFEST
    if _PLAIN_MANIFEST is None:
        import json
        try:
            with open(os.path.join(PLAIN_DIR, "manifest.json"), encoding="utf-8") as fh:
                _PLAIN_MANIFEST = json.load(fh)
        except (OSError, ValueError):
            _PLAIN_MANIFEST = {}
    return _PLAIN_MANIFEST


_RAW_DIGEST_BYTES = {}
_DIGEST_TS = {}


def _raw_digest_bytes(platform="android"):
    """The genuine GetAssetDigestResponse exactly as Niantic sent it."""
    if platform not in _RAW_DIGEST_BYTES:
        try:
            with open(os.path.join(assets_dir(platform), "asset_digest"), "rb") as fh:
                _RAW_DIGEST_BYTES[platform] = fh.read()
        except OSError:
            _RAW_DIGEST_BYTES[platform] = b""
    return _RAW_DIGEST_BYTES[platform]


def _extra_digest(platform="android"):
    """Bundles we built ourselves (e.g. shiny pm0025_s from tools/make_shiny_bundle.py),
    listed in <assets>/extra_digest.json -> {bundle_name: entry}. Re-read on change."""
    path = os.path.join(assets_dir(platform), "extra_digest.json")
    try:
        mt = os.path.getmtime(path)
    except OSError:
        return {}
    hit = _EXTRA_DIGEST.get(platform)
    if hit and hit[0] == mt:
        return hit[1]
    try:
        import json as _json
        with open(path, encoding="utf-8") as fh:
            raw = _json.load(fh)
        out = {}
        for name, e in raw.items():
            if os.path.isfile(os.path.join(assets_dir(platform), name)):
                out[name] = {"asset_id": e["asset_id"], "version": int(e["version"]),
                             "checksum": int(e["checksum"]), "size": int(e["size"]),
                             "key": bytes.fromhex(e["key"])}
    except Exception:
        out = {}
    _EXTRA_DIGEST[platform] = (mt, out)
    _REAL_DIGEST.pop(platform, None)          # merged view must pick the change up
    return out


_EXTRA_DIGEST = {}


def digest_timestamp(platform="android"):
    """The digest's OWN timestamp (field 2). DOWNLOAD_REMOTE_CONFIG_VERSION must
    advertise exactly this value as asset_digest_timestamp_ms, or the client never
    accepts the digest as current and re-requests GET_ASSET_DIGEST forever (observed
    live: 6 fetches in one session, models never usable). maierfelix/POGOServer
    hardcodes the same thing: asset_digest_timestamp_ms == '1467338276561000', which
    is the microsecond value baked into its digest file -- NOT a millisecond clock.

    Per platform: the two digests carry DIFFERENT timestamps (android
    1467338276561000, ios 1467338277329000), so the remote-config response has
    to quote the one matching the digest that client was served."""
    if platform not in _DIGEST_TS:
        raw = _raw_digest_bytes(platform)
        _DIGEST_TS[platform] = (pb.get(pb.decode(raw), 2, pb.WT_VARINT) or 0) if raw else 0
    extras = _extra_digest(platform)
    if extras:
        # Our own bundles (shinies) ride on the genuine digest; bump its timestamp past
        # them so a phone holding the older cached list downloads the new one.
        return max(_DIGEST_TS[platform], max(e["version"] for e in extras.values()))
    return _DIGEST_TS[platform]


def _load_real_digest(platform="android"):
    """Parse assets/asset_digest -> {bundle_name: {asset_id, version, checksum,
    size, key}}. Fields per the 0.29 AssetDigestEntry contract: asset_id=1,
    bundle_name=2, version=3, checksum=4 (fixed32 CRC32 of the DECRYPTED bundle),
    size=5 (encrypted size on the wire), key=6 (16-byte AES key)."""
    _extra_digest(platform)                   # refreshes the cache if extras changed
    if platform in _REAL_DIGEST:
        return _REAL_DIGEST[platform]
    out = _REAL_DIGEST[platform] = {}
    path = os.path.join(assets_dir(platform), "asset_digest")
    if not os.path.isfile(path):
        return out
    with open(path, "rb") as fh:
        data = fh.read()
    for raw in pb.get_all(pb.decode(data), 1):        # repeated AssetDigestEntry
        if not isinstance(raw, bytes):
            continue
        e = pb.decode(raw)
        name = pb.get(e, 2, pb.WT_LEN)
        if not isinstance(name, bytes):
            continue
        name = name.decode("ascii", "replace")
        aid = pb.get(e, 1, pb.WT_LEN)
        key = pb.get(e, 6, pb.WT_LEN)
        out[name] = {
            "asset_id": aid.decode("ascii", "replace") if isinstance(aid, bytes) else name,
            "version":  pb.get(e, 3, pb.WT_VARINT) or 0,
            "checksum": pb.get(e, 4, pb.WT_32) or 0,
            "size":     pb.get(e, 5, pb.WT_VARINT) or 0,
            "key":      key if isinstance(key, bytes) else b"",
        }
    out.update(_extra_digest(platform))
    return out


def _our_bundles(platform="android"):
    """Every pm#### bundle on disk that also has a genuine digest entry, with the
    REAL metadata (version/checksum/size/key). asset_id is kept == bundle_name so
    the existing /asset/<id> download path resolves straight to the file on disk;
    the client treats asset_id opaquely (crypto uses the per-entry key, not the id)."""
    digest = _load_real_digest(platform)
    plain = _plain_manifest() if PLAIN_ASSETS else {}
    out = []
    adir = assets_dir(platform)
    if os.path.isdir(adir):
        for fn in sorted(os.listdir(adir)):
            if not fn.startswith("pm") or fn not in digest:
                continue
            m = digest[fn]
            if fn in plain:
                # decrypted bytes -> no key, our own size + CRC32
                out.append({"asset_id": fn, "bundle_name": fn, "version": m["version"],
                            "checksum": plain[fn]["crc32"], "size": plain[fn]["size"],
                            "key": b""})
                continue
            checksum = m["checksum"]
            if CRC_FIX:
                # The client's load path is decrypt -> ValidateBundle(CRC32) -> create.
                # The genuine digest checksum is NOT zlib-CRC32 of the decrypted bundle
                # (verified: no standard CRC variant matches), so if the client computes
                # a plain CRC32 it will call every bundle corrupt and silently drop the
                # model -- which is exactly what we see (bundle cached on device, nothing
                # rendered). Advertise the CRC32 we actually measure instead.
                pc = _plain_manifest().get(fn)
                if pc:
                    checksum = pc["crc32"]
            out.append({"asset_id": m["asset_id"], "bundle_name": fn,
                        "version": m["version"], "checksum": checksum,
                        "size": m["size"], "key": m["key"]})
    return out


def bundle_path(asset_id):
    """File to serve for a download. asset_id is now the GENUINE Niantic id
    ('<guid>/<version>'), so map it back to its pm#### bundle via the digest.
    Prefers the pre-decrypted copy when PLAIN_ASSETS is on.

    GetDownloadUrlsMessage carries no platform field, but it doesn't need one:
    the android and ios digests share ZERO asset_ids (checked: 0 of 151), so the
    id alone says which set the client is asking for. Search both and serve the
    match -- that's what lets an iPhone and an Android phone play at the same
    time against one server."""
    for platform in ("android", "ios"):
        adir = assets_dir(platform)
        if platform == "ios" and adir == ASSETS_DIR:
            continue                              # ios set not installed
        for bn, m in _load_real_digest(platform).items():
            if m["asset_id"] == asset_id:
                if PLAIN_ASSETS and platform == "android":
                    p = os.path.join(PLAIN_DIR, bn)
                    if os.path.isfile(p):
                        return p
                p = os.path.join(adir, bn)
                if os.path.isfile(p):
                    return p
    name = os.path.basename(asset_id)            # fall back to a bare 'pm####'
    if PLAIN_ASSETS:
        p = os.path.join(PLAIN_DIR, name)
        if os.path.isfile(p):
            return p
    p = os.path.join(ASSETS_DIR, name)
    return p if os.path.isfile(p) else None


def build_get_asset_digest_response(platform="android") -> bytes:
    # GetAssetDigestResponse { digest=1 (repeated), timestamp_ms=2,
    #   result=3 (1=SUCCESS), page_offset=4 }. The client rejects an EMPTY digest
    # as a null response, so include at least one entry. We list our real pm####
    # bundles so the client will fetch them via GET_DOWNLOAD_URLS.
    # Preferred: hand back the GENUINE digest bytes untouched (this is exactly what
    # POGOServer does -- it serves player.asset_digest.buffer verbatim). Rebuilding it
    # risks changing the timestamp/entries the client keys off. We only append the
    # result field, which this 0.29 build wants and which protobuf tolerates anywhere.
    raw = _raw_digest_bytes(platform)
    if raw and not PLAIN_ASSETS:
        # repeated fields may appear anywhere, so appending is safe
        tail = pb.Writer()
        extras = _extra_digest(platform)
        for name, e in extras.items():
            tail.message(1, build_asset_digest_entry(
                e["asset_id"], name, version=e["version"], checksum=e["checksum"],
                size=e["size"], key=e["key"]))
        if extras:
            tail.uint(2, digest_timestamp(platform))            # last value wins
        return raw + tail.uint(3, 1).to_bytes()                 # result = SUCCESS

    w = pb.Writer()
    entries = _our_bundles(platform)
    if not entries:
        # no real digest present -> single placeholder so the client doesn't treat
        # the digest as a null response (enough to reach the map, no models).
        w.message(1, build_asset_digest_entry("A0", "bundle0", version=1, checksum=0, size=1))
    for b in entries:
        w.message(1, build_asset_digest_entry(
            b["asset_id"], b["bundle_name"], version=b["version"],
            checksum=b["checksum"], size=b["size"], key=b["key"]))
    out = w.to_bytes()
    return out + pb.Writer().uint(2, ASSET_TS).uint(3, 1).to_bytes()


def parse_get_download_urls(msg: bytes):
    """GetDownloadUrlsMessage { asset_id = 1 (repeated string) }."""
    f = pb.decode(msg)
    ids = []
    for v in pb.get_all(f, 1):
        if isinstance(v, bytes):
            ids.append(v.decode("utf-8", "replace"))
    return ids


def build_get_download_urls_response(asset_ids, base_url) -> bytes:
    # GetDownloadUrlsResponse { download_urls=1 (repeated DownloadUrlEntry) }
    #   DownloadUrlEntry { asset_id=1, url=2, size=3 int32, checksum=4 uint32 }
    # Field numbers per POGOProtos + maierfelix/POGOServer. (Earlier builds put a
    # result at #1 and the list at #2 with no size/checksum -- WRONG; this path was
    # never reached before so it went unverified.) size/checksum are the genuine
    # digest values so the client's pre-decrypt download check passes.
    digest = _load_real_digest()
    w = pb.Writer()
    for aid in asset_ids:
        entry = pb.Writer().string(1, aid).string(2, f"{base_url}/{aid}")
        m = digest.get(aid)
        if m:
            entry.int_(3, m["size"]).uint(4, m["checksum"])
        w.message(1, entry.to_bytes())
    return w.to_bytes()


def build_item_template(template_id: str, body: bytes = b"") -> bytes:
    # ItemTemplate { template_id=1, pokemon_settings=2, item_settings=3, ... }
    w = pb.Writer().string(1, template_id)
    if body:
        w.raw(body)
    return w.to_bytes()


# ------------------------------------------------------------- GET_MAP_OBJECTS
import struct as _struct
import random as _random
import hashlib as _hashlib
import math as _math
import re as _re
import json as _json
import s2sphere
import world as _world


def _hex_id(seed, n=32):
    """Deterministic random-looking hex id, so fort/spawn ids look like the real
    Niantic ones ('108dc9c703a94b619a53a3c29b5c676f') rather than a padded int."""
    return _hashlib.md5(str(seed).encode()).hexdigest()[:n]

KANTO_MIN, KANTO_MAX = 1, 151        # all of Gen 1 (Kanto)


def _kanto_for(seed):
    # deterministic per-seed so a given cell always shows the same mon (no flicker)
    return _random.Random(seed).randint(KANTO_MIN, KANTO_MAX)


def _f64_to_double(v):
    return _struct.unpack("<d", _struct.pack("<Q", v))[0] if v is not None else 0.0


def parse_get_map_objects(msg: bytes):
    """GetMapObjectsMessage { cell_id=1 (repeated uint64 packed),
    since_timestamp_ms=2, latitude=3 double, longitude=4 double }."""
    f = pb.decode(msg)
    raw = pb.get(f, 1, pb.WT_LEN)
    cell_ids = []
    if isinstance(raw, bytes):
        pos = 0
        while pos < len(raw):
            v, pos = pb._read_varint(raw, pos)
            cell_ids.append(v)
    return cell_ids, _f64_to_double(pb.get(f, 3, pb.WT_64)), _f64_to_double(pb.get(f, 4, pb.WT_64))


def wild_uid(encounter_id):
    """The individual id a wild Pokemon keeps once caught. The ENCOUNTER must show
    the SAME id (and therefore the same IVs/size) that lands in the bag, or the
    post-catch summary can't find the Pokemon it just caught and never pops up.
    world.encounter_uid() picks it once and the catch reuses it."""
    import world
    return world.encounter_uid(encounter_id)


def build_map_pokemon(spawn_id, encounter_id, pokemon_id, lat, lng, expire_ms) -> bytes:
    # MapPokemon { spawn_point_id=1, encounter_id=2 fixed64, pokemon_id=3,
    #   expiration_timestamp_ms=4, latitude=5, longitude=6 }
    # expiration is x1000 like MapCell.current_timestamp_ms -- POGOServer sends
    # `(getTime() + 1e6) * 1e3`. In plain ms the spawn reads as long expired and
    # the client filters it out before drawing.
    return (pb.Writer()
            .string(1, spawn_id)
            .fixed64(2, encounter_id)
            .uint(3, pokemon_id)
            .int_(4, expire_ms * 1000)
            .double(5, lat)
            .double(6, lng)
            .to_bytes())


# Fallback move ids that exist as real Move templates in our game master
# (Bulbasaur's quick_moves), used only if gamedata.py is missing.
_MOVE_1, _MOVE_2 = 214, 221

try:
    import gamedata as _gd                        # generated by tools/convert_gm.py
except ImportError:                               # pragma: no cover
    _gd = None


# Moves an admin picked (trainer_admin.give): uid -> [pokemon_id, quick, charged].
# Moves are otherwise rolled from the uid in the same draw as the IVs, so some
# IV/move pairs never come out of one roll (a 15/15/15 Charizard never knew
# Ember). Kept by uid, so a trade carries them along; kept with the species,
# so an evolution rolls its moves again, as 2016 did. One file for all trainers
# because gym battles look a defender up by uid alone, owner online or not.
_move_picks = None


def _picks_file():
    return datadir.path("move_picks.json")


def _picks():
    global _move_picks
    if _move_picks is None:
        try:
            with open(_picks_file(), encoding="utf-8") as fh:
                raw = _json.load(fh)
            _move_picks = {int(k): [int(x) for x in v] for k, v in raw.items()}
        except (OSError, ValueError, TypeError, AttributeError):
            _move_picks = {}
    return _move_picks


def pick_moves(pokemon_id, uid, quick, charged):
    """Give this Pokemon these moves for good (None = forget the pick)."""
    picks = dict(_picks())
    if quick is None:
        picks.pop(int(uid), None)
    else:
        picks[int(uid)] = [int(pokemon_id), int(quick), int(charged)]
    tmp = _picks_file() + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        _json.dump({str(k): v for k, v in picks.items()}, fh)
    os.replace(tmp, _picks_file())
    global _move_picks
    _move_picks = picks


def moves_for(pokemon_id, uid):
    """The (quick, charged) move ids for one Pokemon, stable for a given uid.

    Everything used to get move_1=214/move_2=221 -- Vine Whip and Tackle, BOTH of
    which are FAST moves. So no Pokemon in the game had a charged move at all,
    and the charged attack animated as `tackle_fast`. Species movesets come
    straight from the game master now.
    """
    try:
        pick = _picks().get(int(uid))
    except (TypeError, ValueError):
        pick = None
    if pick and pick[0] == pokemon_id:
        q1 = pick[1]
        if q1 == 231 and pokemon_id != 129:          # power-0 Splash: Gen 2 Water mons had it, hit for 1
            q1 = 232
        return q1, pick[2]
    if _gd is None:
        return _MOVE_1, _MOVE_2
    q = _gd.QUICK.get(pokemon_id) or [_MOVE_1]
    c = _gd.CHARGED.get(pokemon_id) or [_MOVE_2]
    r = _random.Random(uid)
    return r.choice(q), r.choice(c)


def _ivs(uid):
    """The three IVs for a Pokemon, stable for a given uid."""
    r = _random.Random(uid)
    return r.randint(0, 15), r.randint(0, 15), r.randint(0, 15)


def cpm_for(pokemon_id, cp, iv_a, iv_d, iv_s):
    """The cp_multiplier that makes this Pokemon's CP add up.

    PokemonProto.CpMultiplier is field 20 and we were never sending it, so it
    arrived as 0.0 -- and the client's damage formula is
    (base_attack + iv) * cp_multiplier * ..., so EVERY attack computed zero
    damage and no health bar ever moved. Inverting the CP formula
    CP = (atk * sqrt(def) * sqrt(sta) * cpm^2) / 10
    gives a multiplier consistent with the CP we already handed out, so CP, HP
    and damage all agree instead of being three unrelated numbers.
    """
    st = _gd.STATS.get(pokemon_id) if _gd else None
    if not st:
        return 0.5
    ba, bd, bs = st
    denom = (ba + iv_a) * _math.sqrt(bd + iv_d) * _math.sqrt(bs + iv_s)
    if denom <= 0:
        return 0.5
    cpm = _math.sqrt(max(10.0, float(cp)) * 10.0 / denom)
    # Deliberately NOT clamped to the level-40 maximum (0.7903). The client
    # recomputes the CP it displays from this multiplier, so clamping meant a
    # requested CP the species cannot naturally reach was silently shown much
    # lower -- only 21 of 151 species can hit 2500 and exactly one can hit 4000,
    # which made the High CP event look broken. An event is allowed to hand out
    # Pokemon stronger than the wild game ever could; the ceiling here is only to
    # stop a silly value producing an absurd health bar.
    lo = _gd.CPM[0] if (_gd and _gd.CPM) else 0.094
    return max(lo, min(6.0, cpm))


def cp_at_level(pokemon_id, uid, cpm):
    """The CP this exact individual (its fixed IVs) has at a given cp_multiplier --
    the forward CP formula, so a power-up that steps the multiplier lands on the CP
    the real game would show. Mirrors the inversion in cpm_for()."""
    st = _gd.STATS.get(pokemon_id) if _gd else None
    if not st:
        return 10
    ba, bd, bs = st
    iv_a, iv_d, iv_s = _ivs(uid)
    cp = (ba + iv_a) * _math.sqrt(bd + iv_d) * _math.sqrt(bs + iv_s) * cpm * cpm / 10.0
    return max(10, int(cp))


def move_timing(move_id, fallback_duration=700):
    """(duration_ms, damage_window_start_ms, damage_window_end_ms, energy_delta),
    the windows relative to the action start. The client matches an action to an
    animation through the performer's moveset, so these have to be the move's
    REAL numbers -- an invented duration resolves to nothing and the action is
    dropped without a word in the log."""
    m = _gd.MOVES.get(move_id) if _gd else None
    if not m:
        return fallback_duration, fallback_duration // 3, fallback_duration, 0
    dur, dws, dwe, energy, _power = m
    return dur, dws, dwe, energy


# How much each healing item restores. Max Potion/Max Revive are "full".
POTIONS = {101: 20, 102: 50, 103: 200, 104: 10 ** 9}      # potion..max potion
REVIVES = {201: 0.5, 202: 1.0}                            # revive, max revive


def max_hp(pokemon_id, uid, cp):
    """A Pokemon's full health -- the same stamina formula the battle code uses."""
    return _hp_for(cp, pokemon_id, uid)


def current_hp(c):
    """Stored health, defaulting to full for Pokemon caught before HP was tracked."""
    m = max_hp(c["pokemon_id"], c["uid"], c.get("cp", 100))
    v = c.get("stamina")
    return m if v is None else max(0, min(int(v), m))


# --------------------------------------------------------------------- EGGS
EGG_TIERS = (2.0, 5.0, 10.0)


# The 2016 egg chart ("Pogo in 2016" PDF, Eggs & items), as it stood at the end of
# 2016: Pidgey and Rattata left eggs and Eevee moved to 5 km only (Nov 3, 2016);
# regionals (Farfetch'd, Kangaskhan, Mr. Mime, Tauros) never hatched out of eggs.
EGG_POOLS_2016 = {
    2.0: [1, 4, 7, 10, 13, 21, 25, 35, 39, 41, 74, 129],
    5.0: [23, 27, 29, 32, 37, 43, 46, 48, 50, 52, 54, 56, 58, 60, 63, 66, 69, 72, 77, 79,
          81, 84, 86, 88, 90, 92, 96, 98, 100, 102, 104, 108, 109, 111, 114, 116, 118, 120, 133],
    10.0: [95, 106, 107, 113, 123, 124, 125, 126, 127, 131, 137, 138, 140, 142, 143, 147],
}
# Gen 2 babies (Dec 12, 2016): only while Gen 2 is switched on and their models exist.
EGG_BABIES_2016 = {2.0: [173, 174], 5.0: [172, 175], 10.0: [238, 239, 240]}


def _egg_species_pools():
    if _cfg.get("spawns", "realistic_2016", cast=bool):
        have = set(_gen2_have())
        return {t: list(v) + [b for b in EGG_BABIES_2016[t] if b in have]
                for t, v in EGG_POOLS_2016.items()}
    return _egg_species_pools_derived()


def _egg_species_pools_derived():
    """Split the (non-legendary) Kanto species into 2/5/10 km tiers by how strong
    they can get. Deriving it from the game master's own base stats beats
    inventing an egg chart, and it gives the right feel: commons at 2 km, the
    rare and powerful at 10 km."""
    global _EGG_POOLS
    if _EGG_POOLS is None:
        pool = _spawn_pool()                       # already excludes legendaries
        ranked = sorted(set(pool), key=lambda pid: _max_reachable_cp(pid))
        n = len(ranked)
        _EGG_POOLS = {2.0: ranked[:int(n * 0.55)],
                      5.0: ranked[int(n * 0.55):int(n * 0.85)],
                      10.0: ranked[int(n * 0.85):]}
        for k, v in _EGG_POOLS.items():            # never hand back an empty tier
            if not v:
                _EGG_POOLS[k] = ranked or [1]
    return _EGG_POOLS


def _max_reachable_cp(pokemon_id):
    st = _gd.STATS.get(pokemon_id) if _gd else None
    if not st:
        return 0.0
    a, d, sta = st
    cpm = _gd.CPM[-1] if (_gd and _gd.CPM) else 0.7903
    return ((a + 15) * _math.sqrt(d + 15) * _math.sqrt(sta + 15) * cpm * cpm) / 10


def hatch_species(target_km):
    """(pokemon_id, cp) for an egg of this tier. Hatchlings skew strong, the way
    a 10 km egg felt worth the walk."""
    pools = _egg_species_pools()
    tier = min(EGG_TIERS, key=lambda t: abs(t - float(target_km)))
    rnd = _random.Random()
    custom = []
    for x in (_cfg.get("eggs", f"species_{int(tier)}km") or []):
        try:
            xi = int(x)
        except (TypeError, ValueError):
            continue
        if 1 <= xi <= 151:
            custom.append(xi)
    pid = rnd.choice(custom or pools[tier])
    lo = int(200 + tier * 60)
    hi = int(lo + tier * 110)
    return pid, rnd.randint(lo, hi)


def build_egg_data(egg) -> bytes:
    """An egg is just a PokemonProto with IsEgg set.
    { id=1, is_egg=10, egg_km_walked_target=11, egg_km_walked_start=12,
      egg_incubator_id=25 }."""
    w = (pb.Writer()
         .fixed64(1, egg["uid"])
         .uint(10, 1)                                   # is_egg
         .double(11, float(egg.get("target_km", 2.0)))
         .double(12, float(egg.get("start_km", 0.0))))
    if egg.get("incubator"):
        w.string(25, str(egg["incubator"]))
    return w.to_bytes()


def build_incubator(inc) -> bytes:
    """EggIncubatorProto { item_id=1, item=2, incubator_type=3, uses_remaining=4,
    pokemon_id=5 (uint64), start_km_walked=6, target_km_walked=7 }.

    pokemon_id is a plain VARINT here, unlike PokemonProto.id (fixed64). Sent as
    fixed64 the client skipped it, so every incubator looked EMPTY to it: the egg
    screen showed the wrong egg/incubator pairing until it was reopened, and the
    client kept offering busy incubators ("incubator already in use")."""
    w = (pb.Writer()
         .string(1, str(inc["id"]))
         .uint(2, int(inc.get("item", 901)))
         .uint(3, 1))                                   # INCUBATOR_TYPE_DISTANCE
    if int(inc.get("uses", -1)) >= 0:
        w.int_(4, int(inc["uses"]))
    if inc.get("egg"):
        w.uint(5, int(inc["egg"]))
        w.double(6, float(inc.get("start_km", 0.0)))
        w.double(7, float(inc.get("target_km", 0.0)))
    return w.to_bytes()


def parse_use_item_egg_incubator(msg):
    """UseItemEggIncubatorProto { item_id=1, pokemon_id=2 } -- the client really
    does spell it PokemondId."""
    f = pb.decode(msg)
    iid = pb.get(f, 1, pb.WT_LEN)
    return ((iid.decode("utf-8", "replace") if isinstance(iid, bytes) else ""),
            pb.get(f, 2, pb.WT_64) or pb.get(f, 2, pb.WT_VARINT) or 0)


def build_use_item_egg_incubator_response(incubator_id, egg_uid) -> bytes:
    """UseItemEggIncubatorOutProto { result=1, egg_incubator=2 }."""
    import world
    code, inc = world.use_incubator(incubator_id, egg_uid)
    w = pb.Writer().uint(1, code)
    if code == 1 and inc:
        w.message(2, build_incubator(inc))
    return w.to_bytes()


def build_get_hatched_eggs_response() -> bytes:
    """GetHatchedEggsResponse { success=1 bool, pokemon_id=2 (repeated FIXED64),
    experience_awarded=3, candy_awarded=4, stardust_awarded=5 } -- PARALLEL arrays.
    pokemon_id is the hatchling's UID, not the species. The client's MergeFrom takes
    field 2 only as tag 0x11/0x12 (fixed64, plain or packed): sent as packed VARINTS
    it decoded garbage ids, so no hatch was ever queued and "Oh?" never appeared."""
    import world
    done = world.drain_hatched()
    for h in done:
        h["candy"] = _candy(h["candy"])                        # event candy bonus
        # First of its species: the new-Pokedex-entry bonus, as a catch gets.
        if world.pokedex_is_new(h["pokemon_id"]):
            h["xp"] += max(0, _cfg.get("catching", "xp_new_species", cast=int))
        world.add_xp(h["xp"])
        world.add_candy(pokemon_family(h["pokemon_id"]), h["candy"])
        world.add_stardust(h["stardust"])
        world.pokedex_caught(h["pokemon_id"])
    w = pb.Writer().bool_(1, True)
    if done:
        for h in done:
            w.fixed64(2, h["uid"])
        w.packed_varints(3, [_xp(h["xp"]) for h in done])
        w.packed_varints(4, [h["candy"] for h in done])
        w.packed_varints(5, [h["stardust"] for h in done])
    return w.to_bytes()


ITEM_LUCKY_EGG = 301
ITEM_INCENSE = 401
ITEM_LURE = 501


def parse_use_item_xp_boost(msg):
    """UseItemXpBoostProto { item=1 }."""
    return pb.get(pb.decode(msg), 1, pb.WT_VARINT) or 0


# HoloItemType, read off the client: the applied-item entry has to say WHICH
# kind of buff it is or the game shows no timer at all. This was hardcoded to 1
# (ITEM_TYPE_POKEBALL), so a burning Lucky Egg matched nothing and looked dead.
ITEM_TYPE = {301: 11,      # ITEM_TYPE_XP_BOOST
             401: 10,      # ITEM_TYPE_INCENSE
             501: 8,       # ITEM_TYPE_DISK  (Lure Module)
             902: 9}       # ITEM_TYPE_INCUBATOR


def _applied_item(entry) -> bytes:
    """AppliedItemProto { item=1, item_type=2, expiration_ms=3, applied_ms=4 }."""
    iid = int(entry["item"])
    return (pb.Writer()
            .uint(1, iid)
            .uint(2, ITEM_TYPE.get(iid, 0))
            .int_(3, int(entry["expires_ms"]))
            .int_(4, int(entry["applied_ms"]))
            .to_bytes())


def build_use_item_xp_boost_response(item_id) -> bytes:
    """UseItemXpBoostOutProto { result=1, applied_items=2 }.
    1=SUCCESS 2=INVALID_ITEM_TYPE 3=ALREADY_ACTIVE 4=NO_ITEMS_REMAINING."""
    import world
    if int(item_id) != ITEM_LUCKY_EGG:
        return pb.Writer().uint(1, 2).to_bytes()
    mins = _cfg.get("boosts", "lucky_egg_minutes", cast=float)
    code, entry = world.apply_item(ITEM_LUCKY_EGG, mins)
    code = {1: 1, 2: 3, 3: 4}.get(code, 4)
    w = pb.Writer().uint(1, code)
    if code == 1:
        aw = pb.Writer()
        for a in world.client_applied_items():
            # AppliedItemsProto.Item is field 4, NOT 1. Field 1 is what
            # AppliedItemProto uses internally; putting the list there meant the
            # client read an EMPTY set of active items and showed no buff at all.
            aw.message(4, _applied_item(a))
        w.message(2, aw.to_bytes())
    return w.to_bytes()


def parse_use_incense(msg):
    """UseIncenseActionProto { incense_type=1 (Item) }. 401 when absent."""
    try:
        return pb.get(pb.decode(msg), 1, pb.WT_VARINT) or ITEM_INCENSE
    except Exception:
        return ITEM_INCENSE


def build_use_incense_response(item_id) -> bytes:
    """UseIncenseActionOutProto { result=1, applied_incense=2 }.
    1=SUCCESS 2=ALREADY_ACTIVE 3=NONE_IN_INVENTORY.
    item_id 402 is the Shiny Incense (world.SHINY_INCENSE_BAG_ITEM): it burns for
    shiny.incense_minutes and boosts the shiny rate while it does."""
    import world
    if int(item_id) == world.SHINY_INCENSE_BAG_ITEM:
        mins = _cfg.get("shiny", "incense_minutes", cast=float)
        code, entry = world.apply_item(world.SHINY_INCENSE_BAG_ITEM, mins)
    else:
        mins = _cfg.get("boosts", "incense_minutes", cast=float)
        code, entry = world.apply_item(ITEM_INCENSE, mins)
    w = pb.Writer().uint(1, code)
    if code == 1 and entry:
        w.message(2, _applied_item(entry))
    return w.to_bytes()


def parse_add_fort_modifier(msg):
    """AddFortModifierProto { modifier_type=1, fort_id=2, player_lat=3,
    player_lng=4 }."""
    f = pb.decode(msg)
    fid = pb.get(f, 2, pb.WT_LEN)
    return (pb.get(f, 1, pb.WT_VARINT) or 0,
            fid.decode("utf-8", "replace") if isinstance(fid, bytes) else "",
            _f64_to_double(pb.get(f, 3, pb.WT_64)),
            _f64_to_double(pb.get(f, 4, pb.WT_64)))


def build_add_fort_modifier_response(item_id, fort_id, now_ms,
                                     lat=0.0, lng=0.0) -> bytes:
    """AddFortModifierOutProto { result=1, fort_details=2 }.
    1=SUCCESS 2=FORT_ALREADY_HAS_MODIFIER 3=TOO_FAR_AWAY 4=NO_ITEM_IN_INVENTORY.

    Field 2 is NOT optional in practice: the client holds the lure-placing
    animation open until it gets the refreshed fort back, so answering with a
    bare result left it stuck on that screen until the game was restarted.
    """
    import world
    mins = _cfg.get("boosts", "lure_minutes", cast=float)
    code, _mod = world.add_fort_modifier(fort_id, ITEM_LURE, mins,
                                         world.current().username,
                                         pos=_FORT_LATLNG.get(fort_id))
    w = pb.Writer().uint(1, code)
    if code == 1:
        w.message(2, build_fort_details_response(fort_id, lat, lng))
    return w.to_bytes()


def build_get_incense_pokemon_response() -> bytes:
    """GetIncensePokemonResponse { result=1 (1=AVAILABLE, 2=NOT_AVAILABLE),
    pokemon_id=2, latitude=3, longitude=4, encounter_location=5, encounter_id=6
    (fixed64), disappear_timestamp_ms=7 }.

    Incense Pokemon ride on the ordinary wild spawns (_incense_spawns places one
    beside the trainer every boosts.incense_spawn_seconds). The newest of them is ALSO
    reported here, the way the real server did it: the client draws it as its incense
    Pokemon and opens it with INCENSE_ENCOUNTER, which answers from the same spawn
    table. It sits on the exact spot its map copy does, so the two overlap. (Field
    numbers and result values read off both the 0.29 and 0.35 clients' metadata.)"""
    import world
    now = int(time.time() * 1000)
    user = getattr(world.current(), "username", "")
    # Make them here too: this rides on every request, GET_MAP_OBJECTS doesn't.
    loc = world.player_location(user) or (0.0, 0.0)
    live = [x for x in _incense_spawns(loc[0], loc[1], now)
            if not world.is_despawned(x["eid"])]
    s = max(live, key=lambda x: x["born"]) if live else None
    if not s:
        return pb.Writer().uint(1, 2).to_bytes()          # INCENSE_ENCOUNTER_NOT_AVAILABLE
    return (pb.Writer()
            .uint(1, 1)                                   # INCENSE_ENCOUNTER_AVAILABLE
            .uint(2, int(s["pid"]))
            .double(3, s["lat"])
            .double(4, s["lng"])
            .string(5, s["sid"])
            .fixed64(6, int(s["eid"]))
            .int_(7, int(s["gone"]))
            .to_bytes())


def parse_use_item_capture(msg):
    """UseItemCaptureProto { item=1, encounter_id=2, spawn_point_guid=3 }."""
    f = pb.decode(msg)
    return (pb.get(f, 1, pb.WT_VARINT) or 0,
            pb.get(f, 2, pb.WT_64) or pb.get(f, 2, pb.WT_VARINT) or 0)


def build_use_item_capture_response(item_id, encounter_id) -> bytes:
    """UseItemCaptureOutProto { success=1, item_capture_mult=2, item_flee_mult=3,
    stop_movement=4, stop_attack=5, target_max=6, target_slow=7 }.

    A Razz Berry makes the next ball much likelier to hold and the Pokemon much
    less likely to bolt. The multiplier is remembered against THIS encounter and
    spent on the next throw."""
    import world
    if item_id != ITEM_RAZZ_BERRY or not world.take_item(item_id, 1):
        return pb.Writer().bool_(1, False).to_bytes()
    cap = _cfg.get("catching", "razz_capture_mult", cast=float)
    flee = _cfg.get("catching", "razz_flee_mult", cast=float)
    world.use_berry(encounter_id, cap)
    return (pb.Writer()
            .bool_(1, True)
            .double(2, cap)
            .double(3, flee)
            .bool_(4, True)                  # the berry calms it down
            .to_bytes())


def parse_set_player_team(msg):
    """SetPlayerTeamProto { team=1 }. 1=Mystic(blue) 2=Valor(red) 3=Instinct(yellow)."""
    return pb.get(pb.decode(msg), 1, pb.WT_VARINT) or 0


def build_set_player_team_response(team, username) -> bytes:
    """SetPlayerTeamOutProto { status=1, player=2 }.
    1=SUCCESS 2=TEAM_ALREADY_SET 3=FAILURE."""
    import world
    status, _t = world.set_team(team)
    return (pb.Writer()
            .uint(1, status)
            .message(2, build_player_data(username))
            .to_bytes())


# ===================================================== NEW-TRAINER ONBOARDING
# Only reached when progression.run_tutorial is on and a brand-new trainer is
# being walked through the 2016 first-run flow. Each builder acks the step and
# returns fresh PlayerData so the client's copy stays in step. Request-type
# numbers 401/402/403 follow the same POGOProtos run as the confirmed
# 404/405/406; 163 (ENCOUNTER_TUTORIAL_COMPLETE) is the POGOProtos value -- verify
# from the live log if the starter step misbehaves.
def parse_mark_tutorial(msg):
    """The completed steps from MarkTutorialCompleteMessage { tutorials_completed=1
    repeated enum }. The client sends them PACKED (field 1 = one length-delimited
    blob of varints), so reading field 1 as plain varints returned nothing and no
    step was ever recorded -> onboarding looped forever. Handle both packed and
    unpacked."""
    steps = []
    for v in pb.get_all(pb.decode(msg), 1):
        if isinstance(v, int):
            steps.append(v)
        elif isinstance(v, (bytes, bytearray)):
            pos = 0
            while pos < len(v):
                n, pos = pb._read_varint(v, pos)
                steps.append(n)
    return steps


def build_mark_tutorial_complete_response(username) -> bytes:
    """MarkTutorialCompleteResponse { success=1 bool, player_data=2 }. The steps
    themselves are recorded in rpc.py (world.mark_tutorial) before this is built,
    so the PlayerData below already reflects them."""
    return (pb.Writer()
            .bool_(1, True)
            .message(2, build_player_data(username))
            .to_bytes())


def parse_set_avatar(msg):
    """SetAvatarProto { player_avatar=2 PlayerAvatarProto }. Reads the dress-up
    choices by the slot field numbers in AV_SLOTS."""
    inner = pb.get(pb.decode(msg), 2, pb.WT_LEN)
    look = {}
    if inner is not None:
        pa = pb.decode(inner) if inner else []
        # The client sends its WHOLE avatar, but proto3 leaves out zero values --
        # so a missing slot means 0 and is stored as 0, not skipped (skipping
        # left the previous value in place, e.g. an old hat you'd taken off).
        for name, fld in AV_SLOTS:
            look[name] = pb.get(pa, fld, pb.WT_VARINT) or 0
    return look


def build_set_avatar_response(look, username) -> bytes:
    """SetAvatarResponse { status=1, player_data=2 } (status 1=SUCCESS).

    The look is saved first, so the player_data in this reply (and every later
    GET_PLAYER) carries the new outfit back, exactly as sent."""
    try:
        import world
        if look:
            world.set_avatar(look)
    except Exception:
        pass
    return (pb.Writer()
            .uint(1, 1)
            .message(2, build_player_data(username))
            .to_bytes())


def parse_claim_codename(msg):
    """ClaimCodenameMessage / CheckCodenameAvailableMessage { codename=1 string }."""
    v = pb.get(pb.decode(msg), 1, pb.WT_LEN) or b""
    return v.decode("utf-8", "replace")


def _codename_ok(name):
    # Short colour tags ([red]Ash) are allowed; the 3-15 rule is on what shows.
    return (bool(_re.fullmatch(r"[A-Za-z0-9]{3,15}", colortags.visible(name or "")))
            and len(name or "") <= 60)


def build_claim_codename_response(codename, username) -> bytes:
    """ClaimCodenameResponse { codename=1 string, user_message=2 string,
    is_assignable=3 bool, status=4 enum } -- field numbers VERIFIED against the
    real proto + a known-good server (POGOServer). The earlier version put the
    status in field 1 (which is actually the codename STRING) and never sent field
    4 at all, so the client read status=UNSET(0) and the name screen 'failed'.
    status: 1=SUCCESS 2=NOT_AVAILABLE 3=NOT_VALID."""
    clean = (codename or "").strip()
    if not _codename_ok(clean):
        return (pb.Writer().string(1, clean).string(2, clean)
                .bool_(3, False).uint(4, 3).to_bytes())        # NOT_VALID
    try:
        import world
        world.set_codename(clean)
    except Exception:
        pass
    return (pb.Writer()
            .string(1, clean)          # codename
            .string(2, clean)          # user_message
            .bool_(3, True)            # is_assignable
            .uint(4, 1)                # status = SUCCESS
            .to_bytes())


def build_check_codename_available_response(codename) -> bytes:
    """CheckCodenameAvailableResponse { codename=1, user_message=2, is_assignable=3,
    status=4 } -- same shape as ClaimCodename. On a private server every valid name
    is free."""
    clean = (codename or "").strip()
    ok = _codename_ok(clean)
    return (pb.Writer()
            .string(1, clean)
            .string(2, clean)
            .bool_(3, ok)
            .uint(4, 1 if ok else 3)
            .to_bytes())


def build_suggested_codenames_response(username) -> bytes:
    """GetSuggestedCodenamesResponse { codenames=1 repeated string, success=2 bool }
    -- codenames are field 1 and success is field 2 (had them swapped before)."""
    base = _re.sub(r"[^A-Za-z0-9]", "", username or "Trainer")[:11] or "Trainer"
    picks = [f"{base}{n}" for n in (_random.Random(username).randint(10, 99),
                                    _random.Random(username or "x").randint(100, 999))]
    w = pb.Writer()
    for s in picks:
        w.string(1, s[:15])            # codenames (repeated)
    return w.bool_(2, True).to_bytes()  # success


def parse_encounter_tutorial_complete(msg):
    """EncounterTutorialCompleteProto { pokemon_id=1 }."""
    return pb.get(pb.decode(msg), 1, pb.WT_VARINT) or 0


def build_encounter_tutorial_complete_response(pokemon_id) -> bytes:
    """EncounterTutorialCompleteResponse { result=1, pokemon_data=2,
    capture_award=3 }. The chosen starter (Bulbasaur/Charmander/Squirtle, or
    Pikachu if they walked away) is caught for real: it lands in the collection,
    the Pokedex, and the type medals, exactly like a normal first catch.

    capture_award MUST be sent: without it the client's catch screen fell back to
    its own numbers and showed +1200 Stardust / +200 candy that never arrived.
    Now it shows -- and credits -- the same award as any first catch."""
    import world
    pid = int(pokemon_id or 0)
    if pid not in (1, 4, 7, 25):
        pid = 1
    uid = world.new_uid(pid ^ 0x57A47E)
    # A starter comes in weak -- a low-level individual, like the real one.
    cpm = _gd.CPM[1] if (_gd and _gd.CPM and len(_gd.CPM) > 1) else 0.166
    cp = cp_at_level(pid, uid, cpm)
    world.add_caught(uid, pid, cp)
    world.pokedex_caught(pid)
    world.bump_type(pid)
    award, total_xp = build_capture_award(new_species=True)
    world.add_xp(total_xp)
    world.add_candy(pokemon_family(pid),
                    _candy(_cfg.get("catching", "candy_per_catch", cast=int)))
    world.add_stardust(_cfg.get("catching", "stardust_per_catch", cast=int))
    return (pb.Writer()
            .uint(1, 1)
            .message(2, build_pokemon_data(pid, uid, cp))
            .message(3, award)
            .to_bytes())


_ENCOUNTER_RATES = None


def encounter_rates(pokemon_id):
    """(base_capture_rate, base_flee_rate) from the game master's EncounterSettings
    (PokemonSettings field 7: 1 = capture, 2 = flee) -- Pidgey 0.40 / 0.20, Abra
    0.40 / 0.99, legendaries 0. None for a species the file doesn't have."""
    global _ENCOUNTER_RATES
    if _ENCOUNTER_RATES is None:
        table = {}
        try:
            import struct as _st
            with open(os.path.join(_HERE, "game_master.bin"), "rb") as fh:
                data = fh.read()
            f32 = lambda v: _st.unpack("<f", _st.pack("<I", int(v or 0)))[0]
            for t in pb.get_all(pb.decode(data), 2):
                ps = pb.get(pb.decode(t), 2, pb.WT_LEN)
                if not ps:
                    continue
                p = pb.decode(ps)
                pid = pb.get(p, 1, pb.WT_VARINT)
                enc = pb.get(p, 7, pb.WT_LEN)
                if pid and enc:
                    e = pb.decode(enc)
                    table[int(pid)] = (f32(pb.get(e, 1, pb.WT_32)), f32(pb.get(e, 2, pb.WT_32)))
        except Exception:
            pass
        _ENCOUNTER_RATES = table
    return _ENCOUNTER_RATES.get(int(pokemon_id))


def catch_chance_2016(pokemon_id, cp, ball_id, reticle, berry_mult, spin=0.0, hit_position=None, uid=None):
    """The 2016 catch formula ("Pogo in 2016" PDF, Catching; GamePress's Grand
    Unified Catch Theory): base = base_capture_rate / (2 x CPM), then
    1 - (1 - base) ^ (ball x berry x curve x throw x medal). Great 1.5, Ultra 2,
    Razz 1.5, curve 1.7, throw 1..2 by ring size (in the ring only)."""
    rates = encounter_rates(pokemon_id)
    if not rates or rates[0] <= 0:
        return None
    a, d, st = _ivs(uid) if uid else (7, 7, 7)
    cpm = max(0.094, float(cpm_for(pokemon_id, cp, a, d, st) or 0.5))
    base = min(1.0, rates[0] / (2.0 * cpm))
    _bm = _cfg.get("catching", "ball_mult") or {}
    try:
        mult = float(_bm.get(str(int(ball_id)), {1: 1.0, 2: 1.5, 3: 2.0}.get(int(ball_id), 1.0)))
    except (TypeError, ValueError):
        mult = 1.0
    mult *= max(1.0, float(berry_mult or 1.0))
    if float(spin or 0) >= 0.5:
        mult *= 1.7
    if throw_accuracy_ok(hit_position):
        # normalized_reticle_size is already the 2016 throw multiplier: 1.0 for the
        # biggest ring up to ~2.0 for the smallest (Nice 1.0, Great 1.3, Excellent 1.7).
        mult *= max(1.0, min(2.0, float(reticle or 0)))
    return max(0.0, min(1.0, 1.0 - (1.0 - base) ** mult))


def catch_chance(pokemon_id, cp, ball_id, reticle, berry_mult, hit_position=None):
    """Probability this throw holds.

    Everything used to be a guaranteed catch, which made a Pokeball a formality.
    Stronger Pokemon resist, better balls and better throws help, and a Razz
    Berry multiplies it."""
    if int(ball_id) == 4:                                        # Master Ball never fails
        return 1.0
    base = _cfg.get("catching", "base_catch_rate", cast=float)
    # a 2000 CP Pokemon should be a real fight; a 100 CP one shouldn't
    base *= max(0.18, 1.0 - (max(0, int(cp)) / 3200.0))
    _bm = _cfg.get("catching", "ball_mult") or {}
    try:
        base *= float(_bm.get(str(int(ball_id)), {1: 1.0, 2: 1.5, 3: 2.0}.get(int(ball_id), 1.0)))
    except (TypeError, ValueError):
        base *= {1: 1.0, 2: 1.5, 3: 2.0}.get(int(ball_id), 1.0)
    # The tight-ring aim bonus only counts if the ball actually LANDED in the ring
    # (validated throw); a small ring that clipped the edge gets nothing extra.
    if throw_accuracy_ok(hit_position):
        base *= 1.0 + max(0.0, min(1.0, float(reticle))) * 0.55  # aim helps
    base *= max(1.0, float(berry_mult))
    return max(0.05, min(0.95, base))


def parse_use_item(msg):
    """UseItemPotionProto / UseItemReviveProto { item_id=1, pokemon_id=2 }."""
    f = pb.decode(msg)
    return (pb.get(f, 1, pb.WT_VARINT) or 0,
            pb.get(f, 2, pb.WT_64) or pb.get(f, 2, pb.WT_VARINT) or 0)


def build_use_item_potion_response(item_id, uid) -> bytes:
    """UseItemPotionOutProto { result=1, stamina=2 }.
    1=SUCCESS 2=ERROR_NO_POKEMON 3=ERROR_CANNOT_USE 4=ERROR_DEPLOYED_TO_FORT."""
    import world
    c = world.get_caught(uid)
    if not c:
        return pb.Writer().uint(1, 2).to_bytes()
    if world.is_deployed(uid):
        return pb.Writer().uint(1, 4).to_bytes()
    m = max_hp(c["pokemon_id"], uid, c.get("cp", 100))
    hp = current_hp(c)
    # A potion cannot touch a fainted Pokemon -- that needs a Revive.
    if hp <= 0 or hp >= m or item_id not in POTIONS:
        return pb.Writer().uint(1, 3).to_bytes()           # ERROR_CANNOT_USE
    if not world.take_item(item_id, 1):
        return pb.Writer().uint(1, 3).to_bytes()
    hp = min(m, hp + POTIONS[item_id])
    world.update_caught(uid, stamina=hp)
    return pb.Writer().uint(1, 1).int_(2, hp).to_bytes()


def build_use_item_revive_response(item_id, uid) -> bytes:
    """UseItemReviveOutProto { result=1, stamina=2 }. Revives only work on a
    FAINTED Pokemon, which is the whole point of them."""
    import world
    c = world.get_caught(uid)
    if not c:
        return pb.Writer().uint(1, 2).to_bytes()
    if world.is_deployed(uid):
        return pb.Writer().uint(1, 4).to_bytes()
    m = max_hp(c["pokemon_id"], uid, c.get("cp", 100))
    if current_hp(c) > 0 or item_id not in REVIVES:
        return pb.Writer().uint(1, 3).to_bytes()           # not fainted
    if not world.take_item(item_id, 1):
        return pb.Writer().uint(1, 3).to_bytes()
    hp = max(1, int(m * REVIVES[item_id]))
    world.update_caught(uid, stamina=hp)
    return pb.Writer().uint(1, 1).int_(2, hp).to_bytes()


def build_pokemon_data(pokemon_id, uid, cp=500, extra=None, member=None) -> bytes:
    # PokemonData { id=1 fixed64, pokemon_id=2 enum, cp=3, stamina=4, stamina_max=5,
    #   move_1=6, move_2=7, height_m=15 float, weight_kg=16 float,
    #   individual_attack=17, individual_defense=18, individual_stamina=19 }
    # (VERIFIED against POGOProtos PokemonData.proto.) A bare id/cp triple is legal
    # but leaves the client without moves/IVs to display; fill in a sane creature.
    import world
    e = extra if extra is not None else (world.get_caught(uid) or {})
    # Real health, so the bar means something and a fainted Pokemon reads as 0.
    # (Battle code passes stamina/stamina_max explicitly and still wins here.)
    if "stamina_max" in e:
        hp_max = int(e["stamina_max"])
        hp = int(e.get("stamina", hp_max))
    else:
        hp_max = _hp_for(cp, pokemon_id, uid)
        hp = hp_max if e.get("stamina") is None else max(0, min(int(e["stamina"]), hp_max))
    _m1, _m2 = moves_for(pokemon_id, uid)
    _iv_a, _iv_d, _iv_s = _ivs(uid)
    # Per-individual size, rolled from the uid so it never changes for a given
    # Pokemon. Also what the XL/XS medals are judged on.
    _h_m, _w_kg = pokemon_size(pokemon_id, uid)
    w = (pb.Writer()
         .fixed64(1, uid)
         .uint(2, pokemon_id)
         .int_(3, cp)
         .int_(4, hp).int_(5, max(hp, hp_max))        # stamina / stamina_max
         .uint(6, _m1).uint(7, _m2)                   # move_1 / move_2
         .float_(15, _h_m).float_(16, _w_kg)          # height_m / weight_kg
         .int_(17, _iv_a)                             # individual_attack
         .int_(18, _iv_d)                             # individual_defense
         .int_(19, _iv_s)                             # individual_stamina
         .float_(20, cpm_for(pokemon_id, cp, _iv_a, _iv_d, _iv_s)))
    # deployed_fort_id (field 8) + owner_name (field 9): set for a Pokemon that is
    # guarding a gym. The client counts these to know you have a defender -- without
    # it the Shop shield stays greyed and the defender bonus can never be collected.
    # (POGOProtos calls field 8 an int32, but ids are 32-hex strings here, same as
    # the field-1 id which is really a fixed64, not the int32 POGOProtos claims.)
    # owner_name is the DEFENDING trainer: the battle intro (BattleCountdown.
    # ShowRoundDetails) prints it opposite your name. It used to be your own name for
    # every defender, so training someone else's Pokemon showed you on both sides.
    # `member` = (fort_id, gym member) when the caller already knows which defender
    # this is (it may be another trainer's); otherwise it's one of yours.
    _dep = member or world.deployed_member(uid)
    if _dep:
        w.string(8, _dep[0]).string(9, _member_name(_dep[1], profile=False))
    # What a real 2016 server sent for every caught Pokemon (tags read from the 0.35
    # metadata): pokeball=21, captured_cell_id=22, creation_time_ms=26.
    if e.get("pokeball"):
        w.uint(21, int(e["pokeball"]))
    if e.get("cell"):
        w.uint(22, int(e["cell"]))
    if e.get("caught_ms"):
        w.int_(26, int(e["caught_ms"]))
    if e.get("num_upgrades"):
        w.int_(27, int(e["num_upgrades"]))
    if e.get("favorite"):
        w.int_(29, 1)
    if e.get("nickname"):
        w.string(30, colortags.expand(colortags.clip(str(e["nickname"]), 12)))
    return w.to_bytes()


def build_nearby_pokemon(pokemon_id, distance_m, encounter_id=None) -> bytes:
    # NearbyPokemon { pokemon_id=1, distance_in_meters=2 FLOAT, encounter_id=3 fixed64 }
    # The "nearby tracker" (bottom-right of the map). It draws from 2D icons bundled
    # in the APK, so it shows up even when a 3D model bundle doesn't load.
    # POGOServer omits encounter_id here, so it's optional for us too.
    w = pb.Writer().uint(1, pokemon_id).float_(2, float(distance_m))
    if encounter_id is not None:
        w.fixed64(3, encounter_id)
    return w.to_bytes()


def build_spawn_point(lat, lng) -> bytes:
    # SpawnPoint { latitude=2, longitude=3 }  (note: no field 1)
    return pb.Writer().double(2, lat).double(3, lng).to_bytes()


def build_wild_pokemon(encounter_id, lat, lng, spawn_id, pokemon_id, now_ms,
                       time_till_hidden_ms=15 * 60 * 1000, cp=500) -> bytes:
    # WildPokemon { encounter_id=1 fixed64, last_modified_ts=2 int64,
    #   latitude=3 double, longitude=4 double, spawnpoint_id=5 string,
    #   pokemon_data=7 PokemonData, time_till_hidden_ms=11 int32 }
    # (VERIFIED against POGOProtos 2016 layout — the 0.29 client renders the
    #  live map spawns from THIS list, not catchable_pokemons.)
    return (pb.Writer()
            .fixed64(1, encounter_id)
            .int_(2, now_ms)
            .double(3, lat)
            .double(4, lng)
            .string(5, spawn_id)
            # pokemon_data.id = the uid it will keep when caught (NOT the
            # encounter_id) so the encounter, the bag entry and the captured_pokemon_id
            # from CATCH all refer to the same individual -> the stats summary pops up.
            .message(7, build_pokemon_data(pokemon_id, wild_uid(encounter_id), cp))
            .uint(11, time_till_hidden_ms)
            .to_bytes())


_SEEN_GYMS = {}          # fort_id -> when a map response last carried this gym
_FORT_LATLNG = {}        # stop id -> (lat, lng), from the map responses that carried it:
                         # where a Lure's Pokemon go when its cell isn't in the request


def _lure_pokemon(fort_id, lat, lng, mod, now_ms):
    """ActivePokemon (PokemonFortProto field 13) for a lured stop: a MapPokemonProto
    { spawnpoint_id=1, encounter_id=2 fixed64, pokedex_type_id=3, expiration_time_ms=4,
    latitude=5, longitude=6 } (read off the 0.35 client). This is the Pokemon the game
    draws ON the stop and opens with DISK_ENCOUNTER; without it a lure only thickened
    the wild spawns nearby and the stop itself looked dead. spawnpoint_id is the fort
    id, as the real server sent it. A new one every boosts.lure_pokemon_seconds; once
    caught, the stop is empty until the next one."""
    import world
    every = max(15, _cfg.get("boosts", "lure_pokemon_seconds", cast=int)) * 1000
    slot = now_ms // every
    # It is told to last until the LURE ends, not until its slot does: the client only
    # re-reads a stop when it re-requests that cell, which can be minutes apart, so a
    # 90 s expiry left the stop empty most of the time. A newer slot's Pokemon simply
    # replaces it on the next refresh (and the old one stays catchable meanwhile).
    gone = int(mod.get("expires_ms", 0))
    if gone <= now_ms:
        return None
    eid = (_stable_hash(("lure-on-stop", fort_id, slot)) ^ 0xD15C) & ((1 << 62) - 1)
    if world.is_despawned(eid):
        return None
    r = _random.Random(eid & 0x7FFFFFFF)
    ev = _event_cfg()
    pid = _pick_species(r, ev, lat, lng)
    cp = _pick_cp(r, ev, pid)
    world.remember_spawn(eid, pid, lat, lng, cp, fort_id, gone)
    return (pb.Writer()
            .string(1, fort_id)
            .fixed64(2, eid)
            .uint(3, pid)
            .int_(4, gone)
            .double(5, lat)
            .double(6, lng)
            .to_bytes())


def build_fort(fort_id, lat, lng, now_ms, is_gym=False, remember=True) -> bytes:
    # FortData { id=1, last_modified_ts=2, latitude=3, longitude=4,
    #   owned_by_team=5, guard_pokemon_id=6, guard_pokemon_cp=7, enabled=8,
    #   type=9 (GYM=0, CHECKPOINT=1), gym_points=10, is_in_battle=11,
    #   cooldown_complete_timestamp_ms=14 }
    # The gym fields are what make a Gym render with a team colour and a defender
    # on top of it instead of an empty grey tower.
    w = (pb.Writer()
         .string(1, fort_id)
         .int_(2, now_ms)
         .double(3, lat)
         .double(4, lng))
    if not is_gym:
        if len(_FORT_LATLNG) > 50000:
            _FORT_LATLNG.clear()
        _FORT_LATLNG[fort_id] = (lat, lng)
        # A Lure on the map fort is PokemonFortProto.ActiveFortModifier = 12, and
        # it is just the ITEM ID -- not a message.
        # This was previously written as a message into field 13, which on this
        # proto is ActivePokemon: the client parsed the lure as a Pokemon and
        # CRASHED the moment you tapped the stop.
        import world
        _m = world.fort_modifier(fort_id)
        if _m:
            w.uint(12, int(_m["item"]))
            _lp = _lure_pokemon(fort_id, lat, lng, _m, now_ms)
            if _lp:
                w.message(13, _lp)
    if is_gym:
        import world
        _SEEN_GYMS[fort_id] = time.time()    # the tweak draws a shiny guard on these
        if remember and (lat or lng):
            if len(_GYM_POS) > 50000:
                _GYM_POS.clear()
            _GYM_POS[fort_id] = (lat, lng)     # battle results must keep it here
        guard = world.gym_guard(fort_id)
        # A gym with defenders flies your team's colour; an empty one goes back to
        # NEUTRAL (white/unclaimed). Sending TEAM here unconditionally was a guess
        # at the crash-on-tap -- the real cause was an empty `urls` list, so an
        # unowned gym is safe again.
        if guard:
            pid, cp, _pts = guard
            # whoever holds it -- may be another account's team now
            w.uint(5, world.gym_team(fort_id) or _team()).uint(6, pid).int_(7, cp)
            # Real prestige as gym_points: the client derives the gym LEVEL (and
            # how many defender slots it draws) from this against the same 2016
            # thresholds, so training/attacking is visible on the tower.
            points = world.gym_prestige(fort_id)
        else:
            points = 0
            w.uint(5, 0)                     # NEUTRAL -> white gym
        w.bool_(8, True).uint(9, 0).int_(10, points).bool_(11, False)
    else:
        w.bool_(8, True).uint(9, 1)
        # cooldown_complete_timestamp_ms: without it every map refresh reports the
        # stop as never spun and the client paints it blue again.
        _cd = world.spin_cooldown(fort_id)
        if _cd:
            w.int_(14, _cd)
    return w.to_bytes()


# ----------------------------------------------------- FORT_DETAILS / SEARCH
# Personalized names; chosen deterministically per fort_id so each stop/gym keeps
# its name. (Edit these to taste.)
STOP_NAMES = [
    "Dad's PokeStop", "Home Sweet Home", "The Backyard", "Front Porch Stop",
    "Memory Lane Marker", "Old Neighborhood Stop", "Kanto Korner", "The Big Oak",
    "Mailbox Marker", "Garden Gnome", "Corner Hangout", "The Birdhouse",
    "Sunset Bench", "Grandpa's Spot", "The Lucky Tree",
]
GYM_NAMES = [
    "Dad's Gym", "Home Field Arena", "The Backyard Battleground",
    "Neighborhood Gym", "Living Room League",
]


def _fort_is_gym(fort_id: str) -> bool:
    # Fort ids use the real Niantic shape "<32 hex>.<n>" where the suffix encodes the
    # type (16 = Gym, 11 = PokeStop). The old "GYM"/"FORT" prefix check stopped working
    # when the ids were made authentic, which made every Gym report as a PokeStop.
    return fort_id.rsplit(".", 1)[-1] == "16"


def l17_forts(cid15, now_ms):
    """Forts for ONE requested level-15 cell (~300m across).

    Real 2016 GetMapObjects returns only a HANDFUL of forts per level-15 cell.
    We used to emit 1 Gym + 3 stops in each of the 16 level-17 children = 64 forts
    in a single cell, which is wildly denser than anything Niantic ever sent; a
    client that sanity-checks cell contents can reject the batch outright. Emit a
    realistic 2-3 forts per cell, spread over the cell, deterministic per cell id.
    """
    out = []
    try:
        rnd = _random.Random(cid15 ^ 0xF0E7)
        kids = _l17_centres(cid15)
        if not kids:
            return out                                     # 16 level-17
        per = max(0, _cfg.get("pokestops", "per_l15_cell", cast=int))
        gym_chance = _cfg.get("gyms", "chance_per_l15_cell", cast=float)
        # Sit each stop on a DIFFERENT level-17 child so several in one cell are
        # properly spread out rather than clustered at the centre.
        picks = rnd.sample(kids, min(per + 1, len(kids)))
        for kid, klat, klng in picks[:per]:
            out.append(build_fort(f"{_hex_id(kid)}.11", klat, klng,
                                  now_ms, is_gym=False))
        if rnd.random() < gym_chance and len(picks) > per:
            kid, klat, klng = picks[per]
            out.append(build_fort(f"{_hex_id(kid)}.16", klat, klng,
                                  now_ms, is_gym=True))
    except Exception:
        pass
    return out


def build_fort_details_response(fort_id, lat, lng) -> bytes:
    # FortDetailsResponse { fort_id=1, team_color=2, name=4, image_urls=5,
    #   type=9 (GYM=0, CHECKPOINT=1), latitude=10, longitude=11, description=12 }
    gym = _fort_is_gym(fort_id)
    names = GYM_NAMES if gym else STOP_NAMES
    import world as _w
    _mod = None if gym else _w.fort_modifier(fort_id)
    name = _PLACED_NAMES.get(fort_id) or names[abs(hash(fort_id)) % len(names)]
    w = (pb.Writer()
         .string(1, fort_id)
         .string(4, colortags.fort(name, gym, _w.gym_team(fort_id) if gym else 0)))
    # FortDetailsResponse.image_urls = 5 -- always at least one, same reason.
    w.string(5, _fort_image_url(fort_id))
    w.uint(9, 0 if gym else 1)
    w.double(10, lat)
    w.double(11, lng)
    # description = 12 is left out: OSM places don't come with one.
    if _mod:
        # On the DETAIL screen the lure is a full message -- FortDetailsOutProto
        # .Modifier = 13, ClientFortModifierProto{ type=1, expires=2, by=3 }.
        w.message(13, pb.Writer()
                  .uint(1, int(_mod["item"]))
                  .int_(2, int(_mod["expires_ms"]))
                  .string(3, str(_mod.get("by", "")))
                  .to_bytes())
    return w.to_bytes()


def build_item_award(item_id, count) -> bytes:
    return pb.Writer().uint(1, item_id).int_(2, count).to_bytes()


# ------------------------------------------------------ ENCOUNTER / CATCH
def parse_encounter(msg: bytes):
    """EncounterMessage { encounter_id=1 fixed64, spawnpoint_id=2,
    player_latitude=3, player_longitude=4 }."""
    f = pb.decode(msg)
    return pb.get(f, 1, pb.WT_64)


def parse_catch(msg: bytes):
    """CatchPokemonMessage { encounter_id=1 fixed64, pokeball=2,
    normalized_reticle_size=3 double, spawn_point_guid=4, hit_pokemon=5,
    spin_modifier=6 double, normalized_hit_position=7 double }.

    Returns (encounter_id, pokeball, hit, reticle, spin, hit_position).

    normalized_reticle_size is the ring size AT THE MOMENT OF THE THROW, which is
    what decides the Nice/Great/Excellent tier. normalized_hit_position is where
    the ball actually landed -- the two are independent, so a tight ring plus a
    sloppy throw is what produces "it said Excellent but I missed the circle".
    We used to drop field 7 on the floor; see throw_bonus()."""
    f = pb.decode(msg)
    return (pb.get(f, 1, pb.WT_64),
            pb.get(f, 2, pb.WT_VARINT) or ITEM_POKE_BALL,
            bool(pb.get(f, 5, pb.WT_VARINT)),
            _f64_to_double(pb.get(f, 3, pb.WT_64)),
            _f64_to_double(pb.get(f, 6, pb.WT_64)),
            _f64_to_double(pb.get(f, 7, pb.WT_64)))


# ActivityType values used for catch bonuses
ACT_CATCH = 1
ACT_POKEDEX_ENTRY_NEW = 8
ACT_NICE = 10
ACT_GREAT = 11
ACT_EXCELLENT = 12
ACT_CURVEBALL = 13

# Throw quality comes from normalized_reticle_size: the ring shrinks as you hold,
# and a bigger number means a tighter ring. The client samples it where the ball
# LANDS, not where you released, which is what makes it a real check rather than
# an honour system -- measured over 68 throws in the server log, every miss came
# in as a sentinel ring (exactly 1.00 or 2.00) and every hit as a genuine value in
# 1.01..1.89. Thresholds default to the 2016 game's; tune them in settings.
_ENCOUNTER_SETTINGS = None
# EncounterSettingsProto, read from the client's own metadata so these are exact:
ENC_SPIN_BONUS = 1
ENC_EXCELLENT = 2
ENC_GREAT = 3
ENC_NICE = 4


def encounter_settings():
    """The throw thresholds out of the game master's ENCOUNTER_SETTINGS.

    This is the SAME table the client reads, so it is the only place these
    numbers can live without the two disagreeing: the client decides which
    banner to draw ("Excellent!") from these, and we decide which bonus to pay.
    Hardcode them server-side and a tweak here shows one thing and pays another.

    Stock 2016 values: spin 0.5, excellent 1.7, great 1.3, nice 1.0.
    """
    global _ENCOUNTER_SETTINGS
    if _ENCOUNTER_SETTINGS is None:
        out = {}
        try:
            with open(os.path.join(_HERE, "game_master.bin"), "rb") as fh:
                data = fh.read()
            for t in pb.get_all(pb.decode(data), 2):
                d = pb.decode(t)
                if pb.get(d, 1, pb.WT_LEN) != b"ENCOUNTER_SETTINGS":
                    continue
                sub = pb.get(d, 15, pb.WT_LEN)          # EncounterSettings
                if not sub:
                    break
                for f in pb.decode(sub):
                    if f["wire"] == pb.WT_32:
                        out[f["field"]] = _struct.unpack(
                            "<f", _struct.pack("<I", f["value"] & 0xFFFFFFFF))[0]
                break
        except Exception:
            pass
        _ENCOUNTER_SETTINGS = out
    return _ENCOUNTER_SETTINGS


def _threshold(setting, gm_field, fallback):
    """settings.json wins if set above zero, otherwise the game master.

    Zero means "whatever the client was told", which is what you want almost
    always. Overriding here and NOT editing the game master makes the client
    show one tier and the server pay a different one.
    """
    try:
        v = float(_cfg.get("catching", setting, cast=float) or 0.0)
    except Exception:
        v = 0.0
    if v > 0:
        return v
    return encounter_settings().get(gm_field, fallback)


def _throw_tiers():
    return [(_threshold("reticle_excellent", ENC_EXCELLENT, 1.7),
             ACT_EXCELLENT, "Excellent",
             _cfg.get("catching", "xp_excellent_throw", cast=int)),
            (_threshold("reticle_great", ENC_GREAT, 1.3),
             ACT_GREAT, "Great",
             _cfg.get("catching", "xp_great_throw", cast=int)),
            (_threshold("reticle_nice", ENC_NICE, 1.0),
             ACT_NICE, "Nice",
             _cfg.get("catching", "xp_nice_throw", cast=int))]


def throw_accuracy_ok(hit_position):
    """Did the ball actually land inside the ring?

    The tier comes from the RING size, so on its own it will happily hand out
    "Excellent" for a ball that clipped the edge of the Pokemon while the ring
    happened to be small. Gating on where the ball landed is what makes the
    bonus mean something.

    This client uses normalized_hit_position as a FLAG, not a continuous
    distance -- it is only ever 0.0 or 1.0:

        hitpos 1.0 = the ball landed INSIDE the ring   -> bonus is earned
        hitpos 0.0 = it missed the circle (and on an outright miss the field is
                     simply left at 0.0)               -> no bonus

    So the correct sense is center_is_one, and the gate is ON.

    This is the whole point of the gate, because the tier comes from the RING
    size: without it, holding for a tight ring and then throwing wide still pays
    "Excellent" for a ball that never went near the circle. Every one of the 8
    Excellents in the old logs was exactly that -- ring 1.70..1.88 with
    hitpos=0.0 -- while a real 1.79 landed in the circle scored nothing.

    Do NOT re-derive this sense from log statistics. Both wrong answers look
    plausible: include misses and the 0.0 bucket looks meaningless, and because
    landing a tiny circle is hard, in-circle throws (1.0) skew to LOOSER rings
    than the fake ones (0.0), which reads backwards. It was measured wrong twice
    that way. The ground truth is playing it: a wide throw at an excellent-sized
    ring must score nothing, and a ball in the circle must score.
      center_is_one  -> 1.0 is dead centre (bonus needs value >= tolerance)
      center_is_zero -> 0.0 is dead centre (bonus needs value <= 1 - tolerance)
    Read the `hitpos=` values the log now prints for a few throws and set
    catching.throw_accuracy_sense to whichever matches what you did.
    """
    if not _cfg.get("catching", "require_ball_in_circle", cast=bool):
        return True
    if hit_position is None:
        return True                    # client didn't send it; don't punish that
    tol = _cfg.get("catching", "throw_accuracy_tolerance", cast=float)
    if _cfg.get("catching", "throw_accuracy_sense") == "center_is_zero":
        return float(hit_position) <= (1.0 - tol)
    return float(hit_position) >= tol


def throw_bonus(reticle, spin=0.0, hit_position=None):
    """(activity, label, xp) for the throw, or None for an ordinary one."""
    if not throw_accuracy_ok(hit_position):
        return None
    for threshold, act, label, xp in _throw_tiers():
        if reticle >= threshold:
            return act, label, xp
    return None


def _xp_mult():
    """What world.add_xp multiplies by (Lucky Egg). Every XP figure the client SHOWS
    has to be multiplied by it too: the save was doubled, but the catch screen, the
    spin bubble and the hatch summary all read the base amount, so an active egg
    looked like it did nothing."""
    try:
        import world
        return world.xp_multiplier()
    except Exception:
        return 1


def _xp(n):
    """`n` XP as the client should show it: times _xp_mult(), rounded the way
    world.add_xp rounds it (an event bonus can be 1.5x)."""
    return int(int(n) * _xp_mult() + 0.5)


def _candy_mult():
    """The running event's candy multiplier (events.json candy_bonus, Halloween 2x)."""
    try:
        import events
        return max(1, events.candy_mult())
    except Exception:
        return 1


def _candy(n, chance=False):
    """`n` candy times the event's bonus. A 1.5x bonus rounds half up (3 -> 5); with
    `chance` the odd half is a coin flip instead, so 1 candy averages 1.5, not 2."""
    x = int(n) * _candy_mult()
    if chance and x != int(x):
        import random
        return int(x) + (random.random() < x - int(x))
    return int(x + 0.5)


def build_capture_award(reticle=0.0, spin=0.0, hit_position=None, extra_dust=0, extra_xp=0,
                        new_species=False):
    """CaptureAward { activity_type=1, xp=2, candy=3, stardust=4 } -- four PARALLEL
    repeated arrays, one slot per bonus line the client shows on the catch screen."""
    acts, xps, candy, dust = ([ACT_CATCH],
                              [_cfg.get("catching", "xp_per_catch", cast=int)],
                              [_candy(_cfg.get("catching", "candy_per_catch", cast=int))],
                              [_cfg.get("catching", "stardust_per_catch", cast=int)])
    dust[0] += int(extra_dust)                  # weather-boosted catch
    xps[0] += int(extra_xp)                     # daily catch bonus / streak
    if new_species:                             # "New Pokemon" line on the catch screen
        acts.append(ACT_POKEDEX_ENTRY_NEW)
        xps.append(max(0, _cfg.get("catching", "xp_new_species", cast=int)))
        candy.append(0); dust.append(0)
    bonus = throw_bonus(reticle, spin, hit_position)
    if bonus:
        act, _label, xp = bonus
        acts.append(act); xps.append(xp); candy.append(0); dust.append(0)
    # The game master's SpinBonusThreshold is 0.5, not 1.0 -- hardcoding 1.0 here
    # silently withheld the curveball bonus from every throw spun between the two.
    if spin and spin >= _threshold("spin_bonus_threshold", ENC_SPIN_BONUS, 0.5):
        acts.append(ACT_CURVEBALL)
        xps.append(_cfg.get("catching", "xp_curveball", cast=int))
        candy.append(0); dust.append(0)
    # Returned total is the BASE xp (world.add_xp applies the Lucky Egg itself); the
    # lines the catch screen shows are doubled while one burns, as in the real game.
    return (pb.Writer()
            .packed_varints(1, acts)
            .packed_varints(2, [_xp(x) for x in xps])
            .packed_varints(3, candy)
            .packed_varints(4, dust)
            .to_bytes()), sum(xps)


def fast_catch():
    """True = catching is over quickly: see settings.json catching.fast_catch."""
    try:
        return bool(_cfg.get("catching", "fast_catch", cast=bool))
    except Exception:
        return False


def build_capture_probability(pokemon_id=None, cp=0) -> bytes:
    """CaptureProbability { pokeball_type=1 (repeated enum), capture_probability=2
    (repeated FLOAT), reticle_difficulty_scale=12 }.

    This is what colours the target ring. (It does NOT set how long the ball
    rocks -- Pokeball.GetNumShakes reads the CatchPokemonResponse's miss_percent,
    see _escape_miss_percent.) It used to be a fixed 0.55/0.75/0.9 for every
    Pokemon regardless of what you were facing; now it reports this Pokemon's real
    odds with each ball."""
    balls = [ITEM_POKE_BALL, ITEM_GREAT_BALL, ITEM_ULTRA_BALL]
    if fast_catch() or pokemon_id is None:
        odds = [1.0, 1.0, 1.0] if fast_catch() else [0.55, 0.75, 0.9]
    else:
        odds = [round(catch_chance(pokemon_id, cp, b, 0.0, 1.0), 3) for b in balls]
    balls = balls + [4]                                          # Master Ball: always 1.0
    odds = odds + [1.0]
    return (pb.Writer()
            .packed_varints(1, balls)
            .packed_floats(2, odds)
            .to_bytes())


def build_encounter_response(encounter_id, now_ms) -> bytes:
    """EncounterResponse { wild_pokemon=1, background=2, status=3, capture_probability=4 }
    Status: 1=ENCOUNTER_SUCCESS, 2=NOT_FOUND, 5=NOT_IN_RANGE.

    Tapping a Pokemon sends ENCOUNTER. We used to answer with an EMPTY response,
    which the client reads as 'this spawn is gone' -- so the Pokemon vanished on tap.
    Look the spawn up in world.SPAWNS (recorded when we announced it on the map) and
    hand back the full WildPokemon so the catch screen can open.
    """
    import world
    s = world.get_spawn(encounter_id)
    if not s:
        return pb.Writer().uint(3, 2).to_bytes()          # ENCOUNTER_NOT_FOUND
    world.bump("pokemons_encountered")
    world.pokedex_saw(s["pokemon_id"])
    wild = build_wild_pokemon(encounter_id, s["lat"], s["lng"], s["spawn_id"],
                              s["pokemon_id"], now_ms, 10 * 60 * 1000, cp=s["cp"])
    return (pb.Writer()
            .message(1, wild)
            .uint(3, 1)                                   # ENCOUNTER_SUCCESS
            .message(4, build_capture_probability(s["pokemon_id"], s["cp"]))
            .to_bytes())


def _score_medals(pokemon_id, uid, shiny=False, night=False):
    """Everything a catch counts towards on the Medals page: the 18 type medals,
    the two size medals, Pikachu Fan, and our Shiny Hunter / Night Owl / Shinydex."""
    import world
    if shiny:
        world.record_shiny_catch(pokemon_id)
    if night:
        world.bump("night_caught")
    world.bump_type(pokemon_id)
    _h, w_kg = pokemon_size(pokemon_id, uid)
    if pokemon_id == 129 and is_xl(pokemon_id, w_kg):        # Magikarp
        world.bump("big_magikarp")
    if pokemon_id == 19 and is_xs(pokemon_id, w_kg):         # Rattata
        world.bump("small_rattata")
    if pokemon_id == 25:                                     # Pikachu
        world.bump("pikachu_caught")


DITTO = 132


def is_ditto(encounter_id, pokemon_id):
    """Is this spawn a Ditto in disguise? Fixed per encounter, like shinies, so
    the answer can't change between throws. Ditto never spawns as itself."""
    try:
        if int(pokemon_id) not in {int(x) for x in
                                   (_cfg.get("catching", "ditto_disguises") or [])}:
            return False
        chance = float(_cfg.get("catching", "ditto_chance", cast=float))
    except (TypeError, ValueError):
        return False
    h = _stable_hash(("ditto", int(encounter_id)))
    return (h % 100000) / 100000.0 < max(0.0, min(1.0, chance))


def _ditto_cp(disguise_id, cp, uid):
    """Ditto's CP at the same level the disguise had."""
    try:
        cpm = cpm_for(disguise_id, cp, *_ivs(uid))
        return cp_at_level(DITTO, uid, cpm)
    except Exception:
        return cp


def _escape_miss_percent(roll, chance):
    """miss_percent for a break-out, which is what sets how many times the ball wobbles
    first. The client (Pokeball.GetNumShakes, 0.35 0x2493BC) maps it: < 0.15 -> 3
    wobbles, < 0.5 -> 2, < 0.75 -> 1, else it pops straight out (a catch is always 3 and
    a click). We used to leave it unset (0.0 = 3), and the stock ball animator cut its
    3-wobble break-out short after one rock -- so EVERY break-out came on the first
    wobble and anything past it was a guaranteed catch. (patch_badges.py fixes the
    animator.) Now a near miss wobbles longer than a clear miss, so it can still break
    out on the third."""
    frac = (roll - chance) / max(1e-6, 1.0 - chance)     # 0 = only just failed, 1 = never close
    for band, wobbles, miss in _cfg.get("catching", "escape_wobble_bands") or []:
        if frac < band:
            return float(miss)
    return 0.9


def build_catch_pokemon_response(encounter_id, pokeball, hit, now_ms,
                                 reticle=0.0, spin=0.0, hit_position=None) -> bytes:
    """CatchPokemonResponse { status=1, miss_percent=2, captured_pokemon_id=3,
    capture_award=4 }. CatchStatus: 1=SUCCESS, 2=ESCAPE, 3=FLEE, 4=MISSED."""
    import world
    s = world.get_spawn(encounter_id)
    if not s:
        return pb.Writer().uint(1, 3).to_bytes()          # CATCH_FLEE (unknown spawn)
    if not hit:
        # A missed throw STILL COSTS THE BALL -- it does in the real game, and
        # without this a dropped or wide ball was free, so the counter never
        # moved and you could farm an encounter forever on one Poke Ball.
        world.take_item(pokeball, 1)
        return pb.Writer().uint(1, 4).double(2, 0.0).to_bytes()   # CATCH_MISSED
    if world.pokemon_full():
        # Nowhere to put it. Fleeing is the closest honest answer the protocol has.
        return pb.Writer().uint(1, 3).to_bytes()          # CATCH_FLEE
    if not world.take_item(pokeball, 1):                  # consume the thrown ball
        return pb.Writer().uint(1, 4).double(2, 0.0).to_bytes()   # out of that ball

    # Does it hold? A berry bought for THIS encounter is spent here.
    mult = world.berry_mult(encounter_id)
    # Fast catching: no break-outs and no fleeing, so an encounter is one throw
    # instead of three or four. Together with the capture_probability of 1.0 the
    # ball settles on the first wobble, which is where the rest of the time goes.
    chance = None
    if not fast_catch() and _cfg.get("catching", "formula_2016", cast=bool):
        chance = catch_chance_2016(s["pokemon_id"], s["cp"], pokeball, reticle, mult,
                                   spin, hit_position, s.get("uid") or encounter_id)
    if chance is None:
        chance = 2.0 if fast_catch() else catch_chance(s["pokemon_id"], s["cp"],
                                                       pokeball, reticle, mult,
                                                       hit_position)
    # Mix the seed properly. `encounter_id ^ now_ms` looks random but both values
    # climb together, so their low bits cancel and successive throws came out
    # correlated -- the flee roll never fired once in 64 break-outs.
    seed = (int(encounter_id) * 0x9E3779B97F4A7C15) ^ (int(now_ms) * 0xC2B2AE3D27D4EB4F)
    seed = (seed ^ (seed >> 29)) & 0x7FFFFFFFFFFFFFFF
    rnd = _random.Random(seed)
    roll = rnd.random()
    if roll > chance:
        world.berry_mult(encounter_id, consume=True)      # the berry is used up
        miss = _escape_miss_percent(roll, chance)         # how long the ball wobbles first
        flee = _cfg.get("catching", "flee_chance", cast=float) / max(1.0, mult)
        if _cfg.get("catching", "formula_2016", cast=bool):
            # 2016: the species' own base flee rate after every break-out (5-20%
            # for most, 20% Pidgey/Rattata/Zubat, 99% Abra); berries and balls
            # don't change it.
            _r = encounter_rates(s["pokemon_id"])
            if _r and _r[1] > 0:
                flee = _r[1]
        import research as _rs
        if rnd.random() < flee and not _rs.is_reward(encounter_id):    # research rewards stay
            world.remove_spawn(encounter_id)              # gone for good
            world.mark_despawned(encounter_id, max(_window(now_ms)[1], int(s.get("expires_ms", 0) or 0)))
            return pb.Writer().uint(1, 3).double(2, miss).to_bytes()   # CATCH_FLEE
        return pb.Writer().uint(1, 2).double(2, miss).to_bytes()       # CATCH_ESCAPE - try again
    world.berry_mult(encounter_id, consume=True)
    # NOT `encounter_id ^ 0xC0FFEE` any more -- that is fixed per spawn point, so
    # catching at the same place twice reused the id and the client, which keys
    # Pokemon by id, just overwrote the earlier one.
    uid = world.encounter_uid(encounter_id, forget=True)     # same id the encounter showed
    if world.get_caught(uid):                                # (already owned: can't reuse)
        uid = world.new_uid(encounter_id)
    try:
        import s2sphere
        _cell = s2sphere.CellId.from_lat_lng(
            s2sphere.LatLng.from_degrees(s["lat"], s["lng"])).parent(15).id()
    except Exception:
        _cell = 0
    import shiny as _shiny
    pid, cp = s["pokemon_id"], s["cp"]
    _extra = {"shiny": True} if _shiny.is_shiny(encounter_id, pid) else {}
    if is_ditto(encounter_id, pid):
        # The disguise drops once it's caught: what lands in the collection (and
        # on the summary screen) is a Ditto at the disguise's level.
        pid, cp, _extra = DITTO, _ditto_cp(pid, cp, uid), {}
        world.pokedex_saw(DITTO)
    world.add_caught(uid, pid, cp, pokeball=int(pokeball),
                     cell=int(_cell), **_extra)
    _new_species = world.pokedex_is_new(pid)                 # before it's recorded
    world.pokedex_caught(pid)
    _score_medals(pid, uid, shiny=bool(_extra),
                  night=is_night_owl_catch(now_ms, s["lng"]))
    world.remove_spawn(encounter_id)                      # it's ours now; clear the map
    world.drop_bonus_spawn(world.current().username, encounter_id)
    try:
        import research as _rs
        _rs.reward_caught(world.current().username, encounter_id)   # no longer waiting in Research
    except Exception:
        pass
    # ...and keep it gone. Spawns are regenerated deterministically per window, so
    # without this the next GET_MAP_OBJECTS would put it right back on the map.
    world.mark_despawned(encounter_id, max(_window(now_ms)[1], int(s.get("expires_ms", 0) or 0)))
    # Weather-boosted catch: extra stardust, shown on the catch screen AND credited.
    _wx_dust = 0
    try:
        import weather as _w
        if _w.is_boosted(s["pokemon_id"], s["lat"], s["lng"]):
            _wx_dust = int(round(_cfg.get("catching", "stardust_per_catch", cast=int)
                                 * _cfg.get("weather", "stardust_bonus_percent", cast=float) / 100.0))
    except Exception:
        _wx_dust = 0
    _d_xp, _d_dust, _d_items, _d_days, _d_seventh = world.daily_streak("catch")
    if _d_xp or _d_dust:
        world.log_action({"kind": "daily", "what": "catch", "t": now_ms,
                          "days": _d_days, "xp": _d_xp, "dust": _d_dust})
    award, total_xp = build_capture_award(reticle, spin, hit_position,
                                          extra_dust=_wx_dust + _d_dust, extra_xp=_d_xp,
                                          new_species=_new_species)
    world.add_xp(total_xp)
    # The catch screen has always SHOWN "+candy, +stardust", but nothing ever
    # credited them -- stardust sat at its starting value forever and the only
    # candy you could get was 1 per transfer.
    world.add_candy(pokemon_family(pid),
                    _candy(_cfg.get("catching", "candy_per_catch", cast=int)))
    world.add_stardust(_cfg.get("catching", "stardust_per_catch", cast=int) + _wx_dust + _d_dust)
    return (pb.Writer()
            .uint(1, 1)                                   # CATCH_SUCCESS
            .double(2, 0.0)                               # miss_percent
            # captured_pokemon_id is FIXED64 (the client's parser: tag 0x19 ->
            # ReadFixed64). Sent as a varint, the client dropped it, read the id
            # as 0, and skipped the post-catch summary straight back to the map.
            .fixed64(3, uid)
            .message(4, award)                            # capture_award
            .to_bytes())


# ------------------------------------------------- POKEMON MANAGEMENT (evolve etc)
_EVO = None
_EGG_POOLS = None


def _evo_table():
    """{pokemon_id: {"family": id, "evolves_to": [ids], "candy": n}} read straight
    out of the game master we already serve, so costs match what the client shows."""
    global _EVO
    if _EVO is None:
        table = {}
        try:
            # read game_master.bin DIRECTLY -- going through the response builder
            # made this depend on SERVE_GAME_MASTER being set, so evolution data
            # silently vanished and everything reported CANNOT_EVOLVE.
            gm = os.path.join(_HERE, "game_master.bin")
            with open(gm, "rb") as fh:
                data = fh.read()
            for t in pb.get_all(pb.decode(data), 2):
                tt = pb.decode(t)
                ps = pb.get(tt, 2, pb.WT_LEN)
                if not ps:
                    continue
                p = pb.decode(ps)
                pid = pb.get(p, 1, pb.WT_VARINT)
                if not pid:
                    continue
                raw = pb.get(p, 12, pb.WT_LEN) or b""      # evolution_ids (packed)
                evo, i = [], 0
                while i < len(raw):
                    v, sh = 0, 0
                    while True:
                        b = raw[i]; i += 1
                        v |= (b & 0x7F) << sh
                        if not b & 0x80:
                            break
                        sh += 7
                    evo.append(v)
                table[pid] = {"family": pb.get(p, 21, pb.WT_VARINT) or pid,
                              "evolves_to": evo,
                              "candy": pb.get(p, 22, pb.WT_VARINT) or 0}
        except Exception:
            pass
        _EVO = table
    return _EVO


def pokemon_family(pokemon_id):
    return _evo_table().get(pokemon_id, {}).get("family", pokemon_id)


_POKE_META = None


def _poke_meta():
    """{pokemon_id: {"types": (t1, t2), "height": m, "weight": kg,
                     "height_sd": m, "weight_sd": kg}} from the game master.

    Field numbers read out of the client itself (PokemonSettingsProto):
    Type1=4, Type2=5, PokedexHeightM=15, PokedexWeightKg=16, HeightStdDev=18,
    WeightStdDev=19."""
    global _POKE_META
    if _POKE_META is None:
        table = {}
        try:
            with open(os.path.join(_HERE, "game_master.bin"), "rb") as fh:
                data = fh.read()
            for t in pb.get_all(pb.decode(data), 2):
                ps = pb.get(pb.decode(t), 2, pb.WT_LEN)
                if not ps:
                    continue
                p = pb.decode(ps)
                pid = pb.get(p, 1, pb.WT_VARINT)
                if not pid:
                    continue
                types = tuple(x for x in (pb.get(p, 4, pb.WT_VARINT),
                                          pb.get(p, 5, pb.WT_VARINT)) if x)
                table[pid] = {
                    "types": types,
                    "height": _f32(pb.get(p, 15, pb.WT_32)) or 0.6,
                    "weight": _f32(pb.get(p, 16, pb.WT_32)) or 8.0,
                    "height_sd": _f32(pb.get(p, 18, pb.WT_32)) or 0.05,
                    "weight_sd": _f32(pb.get(p, 19, pb.WT_32)) or 1.0,
                }
        except Exception:
            pass
        try:
            import gen2data as _gg
            for pid_, v in _gg.SPECIES.items():
                table[pid_] = {"types": tuple(x for x in (v[1], v[2]) if x), "height": v[9], "weight": v[10],
                               "height_sd": v[9] * 0.125, "weight_sd": v[10] * 0.125}
        except Exception:
            pass
        _POKE_META = table
    return _POKE_META


def _f32(raw):
    """pb decodes wire-type 5 as a raw uint32; reinterpret it as a float."""
    if raw is None:
        return 0.0
    return _struct.unpack("<f", _struct.pack("<I", raw))[0]


def pokemon_types(pokemon_id):
    """(type,) or (type, type_2) as HoloPokemonType values -- what the type
    medals (Bug Catcher, Fisherman, ...) are counted against."""
    return _poke_meta().get(int(pokemon_id or 0), {}).get("types", ())


# --- battle type effectiveness -----------------------------------------------
# July-2016 multipliers: 1.25x up / 0.8x down (the pre-2017 chart). A Pokemon's
# attack is treated as one of its OWN types (its STAB move) -- the common case,
# and it keeps this to the species type data we already have. This is what makes
# a gym fight a matchup instead of a flat number: HP and victory are read from
# build_attack_gym_response, so a super-effective attacker really does win faster
# and a bad matchup can lose. HoloPokemonType ints, per pokemon_types().
_T = {"normal": 1, "fighting": 2, "flying": 3, "poison": 4, "ground": 5,
      "rock": 6, "bug": 7, "ghost": 8, "steel": 9, "fire": 10, "water": 11,
      "grass": 12, "electric": 13, "psychic": 14, "ice": 15, "dragon": 16,
      "dark": 17, "fairy": 18}


def _mk_chart(pairs):
    return {_T[k]: {_T[x] for x in v.split()} for k, v in pairs.items()}


_SE = _mk_chart({
    "fighting": "normal rock steel ice dark",
    "flying": "fighting bug grass",
    "poison": "grass fairy",
    "ground": "poison rock steel fire electric",
    "rock": "flying bug fire ice",
    "bug": "grass psychic dark",
    "ghost": "ghost psychic",
    "steel": "rock ice fairy",
    "fire": "bug steel grass ice",
    "water": "ground rock fire",
    "grass": "ground rock water",
    "electric": "flying water",
    "psychic": "fighting poison",
    "ice": "flying ground grass dragon",
    "dragon": "dragon",
    "dark": "ghost psychic",
    "fairy": "fighting dragon dark",
})
# Not-very-effective, with immunities folded in as one further step down (0.8),
# so a "no effect" matchup slows the fight rather than stalling it at zero.
_NVE = _mk_chart({
    "normal": "rock steel ghost",
    "fighting": "flying poison bug psychic fairy ghost",
    "flying": "rock steel electric",
    "poison": "poison ground rock ghost steel",
    "ground": "bug grass flying",
    "rock": "fighting ground steel",
    "bug": "fighting flying poison ghost steel fire fairy",
    "ghost": "dark normal",
    "steel": "steel fire water electric",
    "fire": "rock fire water dragon",
    "water": "water grass dragon",
    "grass": "flying poison bug steel fire grass dragon",
    "electric": "grass electric dragon ground",
    "psychic": "steel psychic dark",
    "ice": "steel fire water ice",
    "dragon": "steel fairy",
    "dark": "fighting dark fairy",
    "fairy": "poison steel fire",
})


def type_multiplier(atk_types, def_types):
    """2016 effectiveness of an attacker's STAB move against a (possibly dual)
    defender, using the attacker's most advantageous type. Neutral (1.0) when
    either side's types are unknown, so this can never make a battle worse."""
    atk_types = tuple(atk_types or ())
    def_types = tuple(def_types or ())
    if not atk_types or not def_types:
        return 1.0
    best = 0.0
    for at in atk_types:
        m = 1.0
        for dt in def_types:
            if dt in _SE.get(at, ()):
                m *= 1.25
            elif dt in _NVE.get(at, ()):
                m *= 0.8
        best = max(best, m)
    return best or 1.0


def _effectiveness(move_type, def_types):
    """2016 effectiveness of one MOVE type against a (possibly dual) defender."""
    m = 1.0
    for dt in (def_types or ()):
        if dt in _SE.get(move_type, ()):
            m *= 1.25
        elif dt in _NVE.get(move_type, ()):
            m *= 0.8
    return m


def pokemon_size(pokemon_id, uid):
    """(height_m, weight_kg) for one individual, rolled deterministically from
    its uid around the species' pokedex values. Every Pokemon used to report a
    flat 0.6 m / 8.0 kg, which made the Pokedex size readout meaningless and the
    two size medals unearnable."""
    m = _poke_meta().get(int(pokemon_id or 0))
    if not m:
        return 0.6, 8.0
    rnd = _random.Random((int(uid) or 1) * 0x27D4EB2F)
    # The real game rolls a size multiplier and scales weight by its cube, so a
    # tall Pokemon is heavy too rather than the two drifting apart.
    dev = max(-2.5, min(2.5, rnd.gauss(0.0, 1.0)))
    height = max(0.01, m["height"] + dev * m["height_sd"])
    ratio = height / m["height"] if m["height"] else 1.0
    weight = max(0.01, (m["weight"] + dev * m["weight_sd"]) * (ratio ** 0.5))
    return round(height, 3), round(weight, 3)


def is_xl(pokemon_id, weight_kg):
    """Big enough for the XL medals (Magikarp) -- two standard deviations up."""
    m = _poke_meta().get(int(pokemon_id or 0))
    return bool(m) and weight_kg >= m["weight"] + 2.0 * m["weight_sd"]


def is_xs(pokemon_id, weight_kg):
    """Small enough for the XS medals (Rattata)."""
    m = _poke_meta().get(int(pokemon_id or 0))
    return bool(m) and weight_kg <= m["weight"] - 2.0 * m["weight_sd"]


# ---------------------------------------------------------------- MEDALS
# The Medals page of the trainer profile. All of it comes from
# GET_PLAYER_PROFILE (=121): PlayerProfileOutProto{ result=1, start_time=2,
# badges=3 } with a PlayerBadgeProto{ badge_type=1, rank=2, start_value=3,
# end_value=4, current_value=5 } per medal. Field numbers and the HoloBadgeType
# values below were read out of the client's own global-metadata.dat
# (tools/metadata_fields.py), not from POGOProtos.
BADGE_TRAVEL_KM = 1
BADGE_POKEDEX_ENTRIES = 2
BADGE_CAPTURE_TOTAL = 3
BADGE_EVOLVED_TOTAL = 5
BADGE_HATCHED_TOTAL = 6
BADGE_POKESTOPS_VISITED = 8
BADGE_BIG_MAGIKARP = 11
BADGE_BATTLE_ATTACK_WON = 13
BADGE_BATTLE_TRAINING_WON = 14
BADGE_TYPE_FIRST = 18        # BADGE_TYPE_NORMAL; the 18 type medals run 18..35
BADGE_SMALL_RATTATA = 36
BADGE_PIKACHU = 37

# Windstock's own medals. The 2016 client has no enum names for these, but a
# HoloBadgeType is just an int on the wire and everything about a medal is data:
# the art, title and description are added to the game files by
# tools/patch_badges.py (keep the two lists in step), and the targets below are
# served in the game master next to Niantic's (the medal-earned popup reads
# them from there). An unpatched client shows these with the generic Poke Ball
# medal and a raw text key -- harmless, just unlabelled.
BADGE_SHINY_HUNTER = 38      # shinies caught
BADGE_NIGHT_OWL = 39         # Pokemon caught 7 PM - 6 AM (local)
BADGE_SHINYDEX = 40          # different shiny species caught
CUSTOM_BADGES = {            # badge_type -> (template id, [bronze, silver, gold])
    BADGE_SHINY_HUNTER: ("BADGE_SHINY_HUNTER", [1, 10, 50]),
    BADGE_NIGHT_OWL: ("BADGE_NIGHT_OWL", [10, 100, 1000]),
    BADGE_SHINYDEX: ("BADGE_SHINYDEX", [5, 25, 100]),
}
NIGHT_OWL_HOURS = (19, 6)    # [start, end) local time; matches the medal text


def is_night_owl_catch(now_ms, lng):
    """Local time at the Pokemon's longitude (15 deg per hour, like biomes.is_night),
    so it doesn't depend on the server's timezone."""
    t = time.gmtime(now_ms / 1000.0)
    h = (t.tm_hour + t.tm_min / 60.0 + float(lng or 0.0) / 15.0) % 24.0
    start, end = NIGHT_OWL_HOURS
    return h >= start or h < end


def build_shiny_item_templates():
    """ItemTemplate for the Shiny Incense's Item (402): the 2016 master has no template
    for it, and without one the client won't offer "Use". A copy of ITEM_INCENSE_ORDINARY's
    ItemSettings (field 3) with item_id 402; the lifetime shown is shiny.incense_minutes.
    The Shiny Charm's Item (604, X Miracle) already has a template."""
    mins = int(_cfg.get("shiny", "incense_minutes", cast=float) * 60)
    inc = (pb.Writer().uint(1, mins).uint(4, 300).uint(5, 60).uint(6, 200).to_bytes())
    settings = (pb.Writer().uint(1, 402).uint(2, 10).uint(3, 9)   # item_id, INCENSE type/cat
                .message(13, inc).to_bytes())
    return [pb.Writer().string(1, "ITEM_INCENSE_SPICY").message(3, settings).to_bytes()]


# Generation 2 (#152-251). Models are converted (work/gen2-extract/convert.py) into pm0152..pm0251 bundles; the game
# binary is patched so ids above 151 are looked up in the species table (GameMasterData.Get_Pokemon), and every species
# entry carries the bare number as its template_id (the loader keeps an entry only when template_id == enum name == "152").
import gen2data as _g2
if _gd is not None:
    _g2.install(_gd)
GEN2_SPECIES = tuple(sorted(_g2.SPECIES))


def gen2_enabled():
    """spawns.gen2_enabled (default off): Gen 2 is experimental, so a server only
    shows it when the owner switches it on."""
    try:
        return bool(_cfg.get("spawns", "gen2_enabled", cast=bool))
    except Exception:
        return False


def _gen2_have():
    """Gen 2 ids whose model bundle is installed (either platform's assets folder),
    or none while Gen 2 is switched off."""
    if not gen2_enabled():
        return []
    return [p for p in GEN2_SPECIES if p not in _g2.NO_MODEL and
            any(os.path.isfile(os.path.join(d, "pm%04d" % p)) for d in (ASSETS_DIR, ASSETS_DIR_IOS))]


def _gen2_launch_species():
    if os.environ.get("GEN2_ONLY"):
        return int(os.environ["GEN2_ONLY"])
    return 0


GEN2_NOW = _gen2_launch_species()      # nonzero = a test pin: every Gen 2 spawn is this species


def gen2_ready():
    """True while Gen 2 model bundles are installed."""
    return gen2_enabled() and (bool(GEN2_NOW) or bool(_gen2_have()))


def gen2_pick(rnd):
    """A Gen 2 species for a wild spawn: weighted (first stages common, evolutions rarer, legendaries never)."""
    if GEN2_NOW:
        return GEN2_NOW
    have = _gen2_have()
    w = [_g2.spawn_weight(p) for p in have]
    tot = sum(w)
    if tot <= 0:
        return 152
    x = rnd.random() * tot
    for p, wt in zip(have, w):
        x -= wt
        if x <= 0:
            return p
    return have[-1]


_GEN2_SIZES = None


def _gen2_mesh_height(pid):
    """Height of the converted model in its own units (work/server/gen2_sizes.json); the pokedex height as a fallback."""
    global _GEN2_SIZES
    if _GEN2_SIZES is None:
        try:
            with open(os.path.join(_HERE, "gen2_sizes.json")) as fh:
                _GEN2_SIZES = {int(k): v for k, v in _json.load(fh).items()}
        except (OSError, ValueError):
            _GEN2_SIZES = {}
    return _GEN2_SIZES.get(pid) or _g2.SPECIES[pid][9]


def gen2_visual_height(pid):
    """How tall the model should look on screen: Bulbasaur-sized (0.78) for a 0.7 m Pokemon, compressing the big ones."""
    h = _g2.SPECIES[pid][9]
    return max(0.45, min(2.2, 0.78 * (h / 0.7) ** 0.5))


def build_gen2_templates(master):
    """POKEMON_SETTINGS for every Gen 2 species: Bulbasaur's template (same schema as the 2016 master) with species,
    types, stats, moves, size, family and evolution swapped. template_id = the bare number (see above)."""
    base = None
    for t in pb.get_all(master, 2):
        td = pb.decode(t)
        if pb.get(td, 1, pb.WT_LEN) == b"V0001_POKEMON_BULBASAUR":
            base = pb.decode(pb.get(td, 2, pb.WT_LEN))
            break
    if base is None:
        return []
    out = []
    for pid in GEN2_SPECIES:
        name, t1, t2, hp, a, d, sa, sd, sp, h, wkg, evo = _g2.SPECIES[pid]
        atk, dfn, sta = _g2.stats(pid)
        q, c = _g2.movesets(pid)
        vis = gen2_visual_height(pid)
        scale = vis / max(0.05, _gen2_mesh_height(pid))
        k = vis / 0.78                                              # camera / hit cylinder grow with the model
        wr = pb.Writer()
        for f in base:
            n, wt, v = f["field"], f["wire"], f["value"]
            if n == 1:
                wr.uint(1, pid)
            elif n == 3:
                wr.float_(3, scale)                                 # model_scale
            elif n == 4:
                wr.uint(4, t1)
            elif n == 5:
                if t2:
                    wr.uint(5, t2)
            elif n == 6:                                            # camera: disk radius, cylinder radius, cylinder height, shoulder
                wr.message(6, pb.Writer().float_(1, 0.5723 * k).float_(2, 0.3815 * k).float_(3, 0.763 * k).float_(5, 0.5))
            elif n == 8:
                wr.message(8, pb.Writer().uint(1, sta).uint(2, atk).uint(3, dfn))
            elif n == 9:
                wr.packed_varints(9, q)                             # quick moves
            elif n == 10:
                wr.bytes_(10, bytes(c))                             # charged moves (ids < 128)
            elif n == 12:
                if evo:
                    wr.packed_varints(12, evo)
            elif n == 15:
                wr.float_(15, h)
            elif n == 16:
                wr.float_(16, wkg)
            elif n == 18:
                wr.float_(18, h * 0.125)
            elif n == 19:
                wr.float_(19, wkg * 0.125)
            elif n == 21:
                wr.uint(21, _g2.family(pid))                        # family id
            elif n == 22:
                if evo:
                    wr.uint(22, 25 if _g2.stage(pid) == 0 else 100)  # candy to evolve
            else:
                wr.raw(pb._tag(n, wt) + (pb.varint(len(v)) + v if wt == pb.WT_LEN else
                       pb.varint(v) if wt == pb.WT_VARINT else
                       (v.to_bytes(8 if wt == pb.WT_64 else 4, "little"))))
        out.append(pb.Writer().string(1, "%d" % pid).message(2, wr).to_bytes())
    return out


def build_custom_badge_templates():
    """ItemTemplate { template_id=1, badge_settings=10 { badge_type=1,
    badge_ranks=2, targets=3 packed } } for each custom medal -- the same shape as
    Niantic's BADGE_* templates."""
    out = []
    for bt, (tid, targets) in sorted(CUSTOM_BADGES.items()):
        bs = (pb.Writer().uint(1, bt).uint(2, len(targets) + 1)
              .packed_varints(3, targets).to_bytes())
        out.append(pb.Writer().string(1, tid).message(10, bs).to_bytes())
    return out

# HoloBadgeType for a type medal = BADGE_TYPE_FIRST + (HoloPokemonType - 1),
# which holds for all 18: NORMAL(1)->18 ... FAIRY(18)->35.
def _type_badge(pokemon_type):
    return BADGE_TYPE_FIRST + int(pokemon_type) - 1


_BADGE_TARGETS = None


def _badge_targets():
    """{badge_type: [rank1, rank2, rank3]} from the game master's BadgeSettings
    (badge_type=1, badge_ranks=2, targets=3 packed). Serving thresholds we made
    up would put the client's progress bars out of step with the medal art it
    already has, so read Niantic's own numbers."""
    global _BADGE_TARGETS
    if _BADGE_TARGETS is None:
        table = {}
        try:
            with open(os.path.join(_HERE, "game_master.bin"), "rb") as fh:
                data = fh.read()
            for t in pb.get_all(pb.decode(data), 2):
                bs = pb.get(pb.decode(t), 10, pb.WT_LEN)       # badge settings
                if not bs:
                    continue
                b = pb.decode(bs)
                bt = pb.get(b, 1, pb.WT_VARINT)
                raw = pb.get(b, 3, pb.WT_LEN) or b""
                if bt:
                    table[bt] = _unpack_varints(raw)
        except Exception:
            pass
        for bt, (_tid, targets) in CUSTOM_BADGES.items():
            table[bt] = list(targets)
        _BADGE_TARGETS = table
    return _BADGE_TARGETS


def _unpack_varints(raw):
    out, i = [], 0
    while i < len(raw):
        v, sh = 0, 0
        while i < len(raw):
            b = raw[i]; i += 1
            v |= (b & 0x7F) << sh
            if not b & 0x80:
                break
            sh += 7
        out.append(v)
    return out


def _badge_values():
    """{badge_type: how far the player has got}. Only medals the game master
    actually defines are worth reporting -- the client has no art or targets for
    the rest."""
    import world
    st = world.STATS
    by_type = world.caught_by_type()
    vals = {
        BADGE_TRAVEL_KM: st.get("km_walked", 0.0),
        BADGE_POKEDEX_ENTRIES: st.get("unique_pokedex_entries", 0),
        BADGE_CAPTURE_TOTAL: st.get("pokemons_captured", 0),
        BADGE_EVOLVED_TOTAL: st.get("evolutions", 0),
        BADGE_HATCHED_TOTAL: st.get("eggs_hatched", 0),
        BADGE_POKESTOPS_VISITED: st.get("poke_stop_visits", 0),
        BADGE_BIG_MAGIKARP: st.get("big_magikarp", 0),
        BADGE_BATTLE_ATTACK_WON: st.get("battle_attack_won", 0),
        BADGE_BATTLE_TRAINING_WON: st.get("battle_training_won", 0),
        BADGE_SMALL_RATTATA: st.get("small_rattata", 0),
        BADGE_PIKACHU: st.get("pikachu_caught", 0),
        BADGE_SHINY_HUNTER: st.get("shiny_caught", 0),
        BADGE_NIGHT_OWL: st.get("night_caught", 0),
        BADGE_SHINYDEX: world.shinydex_count(),
    }
    for ptype, n in by_type.items():
        vals[_type_badge(ptype)] = n
    return vals


def badge_progress():
    """[(badge_type, rank, start_value, end_value, current_value)] for every
    medal the client knows about.

    rank = how many targets have been passed. start/end bracket the CURRENT
    rank, so the progress bar fills from the last threshold to the next one."""
    out = []
    targets = _badge_targets()
    values = _badge_values()
    for bt, tgts in sorted(targets.items()):
        if not tgts:
            continue
        cur = values.get(bt, 0)
        rank = sum(1 for t in tgts if cur >= t)
        start = tgts[rank - 1] if rank else 0
        end = tgts[min(rank, len(tgts) - 1)]
        out.append((bt, rank, start, end, cur))
    return out


def build_player_badge(badge_type, rank, start, end, current) -> bytes:
    """PlayerBadge { badge_type=1, rank=2, start_value=3 int32, end_value=4 int32,
    current_value=5 DOUBLE }. current_value is a DOUBLE (verified vs the proto) --
    it was being written as an int varint, so the client read it as garbage and
    every medal showed 0 progress no matter how much you'd done."""
    return (pb.Writer()
            .uint(1, int(badge_type))
            .int_(2, int(rank))
            .int_(3, int(start))
            .int_(4, int(end))
            .double(5, float(current))
            .to_bytes())


def build_player_profile_response(now_ms=None) -> bytes:
    """PlayerProfileOutProto { result=1, start_time=2, badges=3 }.
    result 1=SUCCESS. This request used to fall through to an empty response,
    which is why the Medals page was blank however much you played."""
    import world
    w = pb.Writer().uint(1, 1)
    # "Start date": stored in the save when the trainer was created. (It used to
    # be the save file's ctime -- but every save is written fresh and swapped in,
    # so that was really "last saved", i.e. it showed the last login.)
    w.int_(2, _created_ms())
    for bt, rank, lo, hi, cur in badge_progress():
        w.message(3, build_player_badge(bt, rank, lo, hi, cur))
    return w.to_bytes()


def build_check_awarded_badges_response() -> bytes:
    """CheckAwardedBadgesOutProto { success=1, awarded_badges=2,
    awarded_badge_levels=3 } -- the medal-earned popup. Both lists are packed
    and positional: badge[i] was just awarded at level[i].

    Only ranks we have never announced are sent, so the popup fires once."""
    import world
    badges, levels = [], []
    for bt, rank, _lo, _hi, _cur in badge_progress():
        if rank > world.badge_rank(bt):
            world.claim_badge(bt, rank)
            badges.append(bt)
            levels.append(rank)
    w = pb.Writer().bool_(1, True)
    if badges:
        w.packed_varints(2, badges).packed_varints(3, levels)
    return w.to_bytes()


def badge_name(badge_type):
    """For the server log -- the client shows its own localised names."""
    return _BADGE_NAMES.get(int(badge_type), f"badge {badge_type}")


_BADGE_NAMES = {
    BADGE_TRAVEL_KM: "Jogger", BADGE_POKEDEX_ENTRIES: "Kanto",
    BADGE_CAPTURE_TOTAL: "Collector", BADGE_EVOLVED_TOTAL: "Scientist",
    BADGE_HATCHED_TOTAL: "Breeder", BADGE_POKESTOPS_VISITED: "Backpacker",
    BADGE_BIG_MAGIKARP: "Fisherman", BADGE_BATTLE_ATTACK_WON: "Battle Girl",
    BADGE_BATTLE_TRAINING_WON: "Ace Trainer", BADGE_SMALL_RATTATA: "Youngster",
    BADGE_PIKACHU: "Pikachu Fan",
    BADGE_SHINY_HUNTER: "Shiny Hunter", BADGE_NIGHT_OWL: "Night Owl",
    BADGE_SHINYDEX: "Shinydex",
    18: "Schoolkid", 19: "Black Belt", 20: "Bird Keeper", 21: "Punk Girl",
    22: "Ruin Maniac", 23: "Hiker", 24: "Bug Catcher", 25: "Hex Maniac",
    26: "Depot Agent", 27: "Kindler", 28: "Swimmer", 29: "Gardener",
    30: "Rocker", 31: "Psychic", 32: "Skier", 33: "Dragon Tamer",
    34: "Delinquent", 35: "Fairy Tale Girl",
}


def parse_pokemon_id(msg):
    """Every one of these messages is just { pokemon_id = 1 }."""
    f = pb.decode(msg)
    return pb.get(f, 1, pb.WT_64) or pb.get(f, 1, pb.WT_VARINT) or 0


def build_release_response(uid) -> bytes:
    """ReleasePokemonResponse { result=1, candy_awarded=2 }.
    1=SUCCESS, 2=POKEMON_DEPLOYED, 3=FAILED."""
    import world
    c = world.get_caught(uid)
    if not c:
        return pb.Writer().uint(1, 3).to_bytes()               # FAILED
    if world.is_deployed(uid):
        return pb.Writer().uint(1, 2).to_bytes()               # POKEMON_DEPLOYED
    ok, _why = world.release(uid)
    if not ok:
        return pb.Writer().uint(1, 3).to_bytes()
    fam = pokemon_family(c["pokemon_id"])
    n = _candy(1, chance=True)                                 # 1, or the event's bonus
    world.add_candy(fam, n)
    return pb.Writer().uint(1, 1).int_(2, n).to_bytes()        # SUCCESS, n candy


def build_upgrade_response(uid) -> bytes:
    """UpgradePokemonResponse { result=1, upgraded_pokemon=2 }.
    1=SUCCESS, 2=NOT_FOUND, 3=INSUFFICIENT_RESOURCES, 5=IS_DEPLOYED."""
    import world
    c = world.get_caught(uid)
    if not c:
        return pb.Writer().uint(1, 2).to_bytes()
    if world.is_deployed(uid):
        return pb.Writer().uint(1, 5).to_bytes()
    pid = c["pokemon_id"]
    fam = pokemon_family(pid)

    newcp = None
    if _cfg.get("pokemon", "real_powerups", cast=bool):
        try:
            import leveling
            iv_a, iv_d, iv_s = _ivs(uid)
            cur = leveling.level_index_for_cpm(cpm_for(pid, c["cp"], iv_a, iv_d, iv_s))
            trainer_level, _ = world.stats()
            target = cur + 1
            # Already maxed, or the next step is above what your trainer level
            # allows: the real client greys the button -> UPGRADE_NOT_AVAILABLE.
            if target > leveling.MAX_INDEX or target > leveling.max_index_for_trainer(trainer_level):
                return pb.Writer().uint(1, 4).to_bytes()
            _cpm, cost_dust, cost_candy = leveling.LEVELS[cur]
            if not world.spend(fam, cost_candy, cost_dust):
                return pb.Writer().uint(1, 3).to_bytes()       # can't afford it
            newcp = cp_at_level(pid, uid, leveling.LEVELS[target][0])
        except Exception:
            newcp = None               # leveling unavailable: fall back to flat

    if newcp is None:
        cost_candy = _cfg.get("pokemon", "powerup_candy", cast=int)
        cost_dust = _cfg.get("pokemon", "powerup_stardust", cast=int)
        if not world.spend(fam, cost_candy, cost_dust):
            return pb.Writer().uint(1, 3).to_bytes()           # can't afford it
        gain = _cfg.get("pokemon", "powerup_cp_gain", cast=int)
        newcp = int(c["cp"] * (1 + gain / 100.0)) + 10

    upd = world.update_caught(uid, cp=newcp,
                              num_upgrades=int(c.get("num_upgrades", 0)) + 1)
    return (pb.Writer()
            .uint(1, 1)
            .message(2, build_pokemon_data(upd["pokemon_id"], uid, newcp))
            .to_bytes())


def build_evolve_response(uid) -> bytes:
    """EvolvePokemonResponse { result=1, evolved_pokemon_data=2,
    experience_awarded=3, candy_awarded=4 }.
    1=SUCCESS, 2=MISSING, 3=INSUFFICIENT_RESOURCES, 4=CANNOT_EVOLVE, 5=DEPLOYED."""
    import world
    c = world.get_caught(uid)
    if not c:
        return pb.Writer().uint(1, 2).to_bytes()
    if world.is_deployed(uid):
        return pb.Writer().uint(1, 5).to_bytes()
    info = _evo_table().get(c["pokemon_id"], {})
    evo = info.get("evolves_to") or []
    if not evo:
        return pb.Writer().uint(1, 4).to_bytes()               # CANNOT_EVOLVE
    need = info.get("candy") or 25
    fam = info.get("family", c["pokemon_id"])
    if not world.spend(fam, need, 0):
        return pb.Writer().uint(1, 3).to_bytes()
    new_id = _random.Random(uid).choice(evo)                   # Eevee branches
    newcp = int(c["cp"] * 1.6) + 20
    world.update_caught(uid, pokemon_id=new_id, cp=newcp)
    xp = _cfg.get("pokemon", "evolve_xp", cast=int)
    if world.pokedex_is_new(new_id):                           # new Pokedex entry
        xp += max(0, _cfg.get("catching", "xp_new_species", cast=int))
    world.add_xp(xp)
    world.add_candy(fam, 1)                                    # evolving pays 1 back
    world.bump("evolutions")                                   # Scientist medal
    world.pokedex_caught(new_id)                               # the new form is yours
    world.bump_type(new_id)
    return (pb.Writer()
            .uint(1, 1)
            .message(2, build_pokemon_data(new_id, uid, newcp))
            .int_(3, _xp(xp))
            .int_(4, 1)
            .to_bytes())


def build_nickname_response(uid, nickname) -> bytes:
    """NicknamePokemonResponse { result=1 } (1=SUCCESS)."""
    import world
    # Stored with its short colour tags; only the visible letters count to 12.
    world.update_caught(uid, nickname=colortags.clip(nickname, 12)[:80])
    return pb.Writer().uint(1, 1).to_bytes()


def build_favorite_response(uid, is_fav) -> bytes:
    """SetFavoritePokemonResponse { result=1 } (1=SUCCESS)."""
    import world
    world.update_caught(uid, favorite=1 if is_fav else 0)
    return pb.Writer().uint(1, 1).to_bytes()


# ------------------------------------------------------------- GYM BATTLES
# BattleState: 1=ACTIVE 2=VICTORY 3=DEFEATED 4=TIMED_OUT (all VERIFIED against
# POGOProtos BattleState.proto).
BS_ACTIVE, BS_VICTORY, BS_DEFEATED, BS_TIMED_OUT = 1, 2, 3, 4
# BattleType: 0=UNSET 1=NORMAL 2=TRAINING. Leaving this UNSET meant the client
# never knew which kind of battle to run, so it started one and then refused to
# send a single ATTACK_GYM. Attacking your OWN team's gym is TRAINING.
BT_NORMAL, BT_TRAINING = 1, 2
# BattleActionType (VERIFIED against POGOProtos BattleActionType.proto):
# 1=ATTACK 2=DODGE 3=SPECIAL_ATTACK 5=FAINT 6=PLAYER_JOIN 7=PLAYER_QUIT
# 8=VICTORY 9=DEFEAT. QUIT is what the client sends when you swipe out of a
# gym battle (flee); handling it lets the fight end cleanly instead of leaving
# a stale battle behind.
BA_ATTACK, BA_DODGE, BA_SPECIAL, BA_FAINT = 1, 2, 3, 5
BA_SWAP = 4                   # SWAP_POKEMON: next team member in (or a manual swap)
BA_PLAYER_JOIN, BA_QUIT, BA_VICTORY, BA_DEFEAT = 6, 7, 8, 9


def _battle_pokemon_info(pokemon_id, uid, cp, hp, energy=0, extra=None,
                         hp_max=None, member=None) -> bytes:
    """BattlePokemonInfo { pokemon_data=1, current_health=2, current_energy=3 }.
    The HP BAR the client draws comes from pokemon_data.stamina/stamina_max, so
    those must carry the battle HP -- leaving stamina_max at 20 made a 260-HP
    defender look nearly dead and the fight ended on the first tap."""
    e = dict(extra or {})
    e["stamina"] = int(hp)
    e["stamina_max"] = int(hp_max if hp_max is not None else max(hp, 1))
    return (pb.Writer()
            .message(1, build_pokemon_data(pokemon_id, uid, cp, extra=e, member=member))
            .int_(2, int(hp))
            .int_(3, int(energy))
            .to_bytes())


def _battle_participant(pokemon_id, uid, cp, hp, trainer, level, hp_max=None,
                        reserve=(), active=True, avatar=None, member=None) -> bytes:
    """BattleParticipant { active_pokemon=1, trainer_public_profile=2,
    reserve_pokemon=3, defeated_pokemon=4 }.

    `reserve` is the rest of the attacking team (BattlePokemonInfo bytes). The
    client builds your side of the battle from this -- active + reserve -- and it
    can only swap to a Pokemon that is in that list: with only the active one
    listed, a faint left nothing to swap to and the battle screen just sat there.
    active=False leaves active_pokemon out, which is how a DEFEAT's results tell
    the client there is nobody left to send into a next battle."""
    profile = (pb.Writer().string(1, trainer).int_(2, level)
               .message(3, build_player_avatar(avatar)).to_bytes())
    w = pb.Writer()
    if active:
        w.message(1, _battle_pokemon_info(pokemon_id, uid, cp, hp, hp_max=hp_max,
                                          member=member))
    w.message(2, profile)
    for r in reserve:
        w.message(3, r)
    return w.to_bytes()


def _hp_for(cp, pokemon_id=None, uid=None):
    """Battle HP.

    Uses the REAL stamina formula, (base_stamina + iv) * cp_multiplier, whenever
    we know the species. The old cp*0.6+20 gave a 1200-CP defender 740 HP while
    a hit takes off ~12 -- 60 taps to win, which just reads as "attacks do no
    damage". Real max HP for that Pokemon is about 100, so a fight now runs the
    handful of hits it should, and the bar agrees with the CP on screen.
    """
    if pokemon_id is not None and uid is not None and _gd and pokemon_id in _gd.STATS:
        _ba, _bd, bs = _gd.STATS[pokemon_id]
        iv_a, iv_d, iv_s = _ivs(uid)
        return max(10, int((bs + iv_s) * cpm_for(pokemon_id, cp, iv_a, iv_d, iv_s)))
    return max(20, int(cp * 0.6) + 20)


def _battle_damage(atk_pid, atk_uid, atk_cp, def_pid, def_uid, def_cp, move_id,
                   own_types, tgt_types):
    """One hit's damage by the REAL 2016 formula:

        floor(0.5 * power * (Atk / Def) * STAB * effectiveness) + 1

    where Atk/Def are the effective stats -- (base + iv) * cp_multiplier -- of the
    two Pokemon. The client runs this same simulation locally to animate the swing,
    so matching it here is what keeps the HP BAR in step with the damage: the old
    flat `attack_damage`/`defender_damage` numbers had no relation to what the
    client computed, so the bar it drew and the HP we reported disagreed and the
    bar jumped. Returns None when we lack the species/move data, so the caller can
    fall back to the flat config values.
    """
    m = _gd.MOVES.get(move_id) if _gd else None
    if not (m and _gd and atk_pid in _gd.STATS and def_pid in _gd.STATS):
        return None
    power = m[4]
    if not power:
        return 1                              # a no-power move still chips 1 HP
    ba, _bd, _bs = _gd.STATS[atk_pid]         # attacker's base ATTACK
    _ad, bd, _ds = _gd.STATS[def_pid]         # defender's base DEFENSE
    ia_a, ia_d, ia_s = _ivs(atk_uid)
    id_a, id_d, id_s = _ivs(def_uid)
    atk = (ba + ia_a) * cpm_for(atk_pid, atk_cp, ia_a, ia_d, ia_s)
    dfn = (bd + id_d) * cpm_for(def_pid, def_cp, id_a, id_d, id_s)
    if dfn <= 0:
        return None
    mt = _gd.MOVE_TYPES.get(move_id)
    stab = 1.25 if (mt and mt in (own_types or ())) else 1.0
    eff = _effectiveness(mt, tgt_types) if mt else type_multiplier(own_types, tgt_types)
    return max(1, int(0.5 * power * (atk / dfn) * stab * eff) + 1)


def _defender_hp(m):
    """(current, max) for a gym defender.

    Damage STICKS between attacks -- world.set_gym_hp() saves it with the gym --
    and heals back over gyms.defender_heal_minutes, so a gym can be worn down by
    attacks in quick succession but recovers if it is left alone. Never reports 0:
    a defender nobody can fight would leave the gym unbeatable while its prestige
    still stands, and prestige, not HP, is what decides who holds it."""
    import world as _w                       # noqa: F401  (kept symmetrical)
    hp_max = _hp_for(m["cp"], m["pokemon_id"], m["uid"])
    stored = m.get("stamina")
    if stored is None:
        return hp_max, hp_max
    hp = max(0, min(int(stored), hp_max))
    mins = _cfg.get("gyms", "defender_heal_minutes", cast=float)
    hurt = m.get("hurt_ms")
    if mins > 0 and hurt:
        elapsed = max(0, int(time.time() * 1000) - int(hurt))
        hp += int(hp_max * (elapsed / (mins * 60_000.0)))
    return max(1, min(hp, hp_max)), hp_max


def parse_start_gym_battle(msg):
    """StartGymBattleMessage { gym_id=1, attacking_pokemon_ids=2 (repeated fixed64),
    defending_pokemon_id=3, player_latitude=4, player_longitude=5 }."""
    f = pb.decode(msg)
    gid = pb.get(f, 1, pb.WT_LEN)
    # attacking_pokemon_ids is `repeated fixed64` and the client sends it PACKED,
    # so it arrives as ONE length-delimited blob of 8-byte ids -- not as separate
    # fixed64 fields. Reading it as ints found nothing, so every battle reported
    # ERROR_ALL_POKEMON_FAINTED. Handle both encodings.
    attackers = []
    for v in pb.get_all(f, 2):
        if isinstance(v, int):
            attackers.append(v)                       # unpacked fixed64
        elif isinstance(v, bytes):
            for i in range(0, len(v) - 7, 8):         # packed: 8 bytes each
                attackers.append(_struct.unpack_from("<Q", v, i)[0])
    return (gid.decode("utf-8", "replace") if isinstance(gid, bytes) else "",
            attackers, pb.get(f, 3, pb.WT_VARINT) or pb.get(f, 3, pb.WT_64) or 0)


# A gym RUN is one trip through a gym's defenders. The client fights them as a
# chain of separate battles -- each defender is its own START_GYM_BATTLE, and a
# VICTORY carrying BattleResults.next_defender_pokemon_id is what makes it ask for
# the next one (read from the 0.29/0.35 client: GymBattleState.ObserveBattleFrames
# -> RequestNextBattleWhenReady). The run remembers who has fallen and which of
# your team is still standing across those battles. Keyed (trainer, gym).
_RUNS = {}
_RUN_IDLE_MS = 180_000
# Where each gym is, from GET_GYM_DETAILS: BattleResults carry a full GymState,
# whose FortData must keep the gym where the map has it.
_GYM_POS = {}


def _gym_state_bytes(gym_id, now_ms) -> bytes:
    """GymState { fort_data=1, memberships=2 } as it stands right now."""
    import world
    lat, lng = _GYM_POS.get(gym_id, (0.0, 0.0))
    known = bool(lat or lng)
    if not known:
        try:
            lat, lng = world.player_location(world.current().username) or (0.0, 0.0)
        except Exception:
            pass
    gs = pb.Writer().message(1, build_fort(gym_id, lat, lng, now_ms, is_gym=True,
                                           remember=known))
    for m in world.gym_members(gym_id):
        gs.message(2, build_gym_membership(m, gym_id))
    return gs.to_bytes()


def _team_reserve(team, active_uid, defender_uid=None, fresh=False, fainted=()):
    """BattlePokemonInfo for every other still-standing member of the team.
    fresh=True (training) reports everyone at full health. `fainted` are the ones
    knocked out earlier in this run -- in training their stored HP never drops, so
    this list is the only thing that keeps them out."""
    import world
    out = []
    for u in team:
        if u == active_uid or u in fainted:
            continue
        c = world.get_caught(u)
        if not c or current_hp(c) <= 0 or c["uid"] == defender_uid or world.is_deployed(u):
            continue
        cmax = _hp_for(c["cp"], c["pokemon_id"], c["uid"])
        out.append(_battle_pokemon_info(c["pokemon_id"], c["uid"], c["cp"],
                                        cmax if fresh else min(current_hp(c), cmax),
                                        hp_max=cmax))
    return out


def build_start_gym_battle_response(gym_id, attacker_uids, defender_uid, now_ms) -> bytes:
    """StartGymBattleResponse { result=1, battle_start_timestamp_ms=2,
    battle_end_timestamp_ms=3, battle_id=4, defender=5, battle_log=6 }.
    1=SUCCESS 3=GYM_NEUTRAL 5=GYM_EMPTY 8=ALL_POKEMON_FAINTED 13=NOT_IN_RANGE."""
    import world
    members = world.gym_members(gym_id)
    if not members:
        return pb.Writer().uint(1, 5).to_bytes()               # GYM_EMPTY
    defender = next((m for m in members if m["uid"] == defender_uid),
                    max(members, key=lambda m: m.get("cp", 0)))
    import gymv2
    if gymv2.on() and world.gym_team(gym_id) == world.my_team():
        return pb.Writer().uint(1, 4).to_bytes()   # gym v2: no training, feed instead
    # A Pokemon defending the gym cannot also attack it. Allowing that gave both
    # participants the SAME ActivePokemonId, so the client could not tell the two
    # sides apart -- it quietly restarted the battle under a fresh id, and every
    # reply we sent for the old id came back as "mismatched battleId".
    user = world.current().username
    run = _RUNS.get((user, gym_id))
    if run and (now_ms - run["ts"] > _RUN_IDLE_MS
                or defender["uid"] not in run["lineup"]
                or defender["uid"] in run["beaten"]):
        run = None                       # stale, or a different trip -- start over
    out_of_it = set(run.get("fainted", ())) if run else set()

    def _usable(c):
        return (c is not None and current_hp(c) > 0
                and c["uid"] != defender["uid"]
                and c["uid"] not in out_of_it
                and not world.is_deployed(c["uid"]))
    if run:
        # The next battle of a run: carry on with whoever is standing, starting
        # with the Pokemon that won the last one.
        order = [run["active"]] + [u for u in run["team"] if u != run["active"]]
        atk = next((c for c in (world.get_caught(u) for u in order) if _usable(c)), None)
    else:
        atk = next((c for c in (world.get_caught(u) for u in attacker_uids)
                    if _usable(c)), None)
    if atk is None:
        # Fall back to your strongest healthy Pokemon. The client's chosen team
        # should normally be honoured, but refusing the battle outright over a
        # parsing detail is much worse than picking a sensible attacker.
        healthy = [c for c in world.caught() if _usable(c)]
        if healthy:
            atk = max(healthy, key=lambda c: c.get("cp", 0))
    if atk is None:
        return pb.Writer().uint(1, 8).to_bytes()               # ALL_POKEMON_FAINTED

    is_raid = bool(defender.get("raid"))
    bid = "B%x%04x" % (now_ms, (defender["uid"] ^ atk["uid"]) & 0xFFFF)
    dhp, dmax = _defender_hp(defender)
    # Your Pokemon carries the damage it took in the last fight. Reporting its max
    # here is what made the bar wrong: a half-dead attacker opened FULL and then
    # dropped a chunk on the first tap.
    amax = _hp_for(atk["cp"], atk["pokemon_id"], atk["uid"])
    ahp = max(1, min(current_hp(atk), amax))
    # Training is practice: your Pokemon go in at full health and nothing that
    # happens in the fight sticks -- not to them, not to your team's defenders.
    if world.gym_team(gym_id) == world.my_team() and not is_raid:
        ahp = amax
    # Same-team gyms are TRAINING; enemy gyms are NORMAL (attack). The client runs
    # the fight locally and -- measured on this build -- will enter combat for a
    # TRAINING battle but NOT a NORMAL one, so enemy battles open and then freeze
    # ("can't attack"). battles.attack_as_training forces the TRAINING type for
    # enemy gyms too, as a workaround, so you can actually fight (the server still
    # clears the gym on victory).
    if world.gym_team(gym_id) == world.my_team() or _cfg.get(
            "battles", "attack_as_training", cast=bool):
        btype = BT_TRAINING
    else:
        btype = BT_NORMAL
    # Prestige: are we TRAINING our own team's gym (raise it) or ATTACKING an enemy
    # one (drain it)? The reported battle type is forced to TRAINING as a client
    # workaround, so decide from the real team relationship instead. `lineup` is a
    # snapshot of every defender (weakest first) so one battle run works through the
    # whole gym, and `beaten` tracks who's fallen this run without mutating the gym
    # until it's over.
    friendly = (world.gym_team(gym_id) == world.my_team()) and not is_raid
    if run is None:
        # First battle of a trip: the defender the client picked, then the rest
        # weakest first. Your team is the one you chose, in that order.
        team = [atk["uid"]] + [c["uid"] for c in
                               (world.get_caught(u) for u in attacker_uids)
                               if _usable(c) and c["uid"] != atk["uid"]]
        run = {"lineup": [defender["uid"]] + [m["uid"] for m in
                          sorted(members, key=lambda m: m.get("cp", 0))
                          if m["uid"] != defender["uid"]],
               "beaten": [], "fainted": [], "team": team, "active": atk["uid"],
               "ts": now_ms}
        _RUNS[(user, gym_id)] = run
    run["ts"] = now_ms
    run["active"] = atk["uid"]
    lineup = run["lineup"]
    # Battles walked away from never "finish", so nothing else ever drops them.
    for old, ob in list(world.BATTLES.items()):
        if now_ms - int(ob.get("start", now_ms)) > 600_000:
            world.BATTLES.pop(old, None)
    for key, r in list(_RUNS.items()):
        if now_ms - int(r.get("ts", now_ms)) > _RUN_IDLE_MS:
            _RUNS.pop(key, None)
    world.BATTLES[bid] = {"gym": gym_id, "attacker": atk["uid"],
                          "defender": defender["uid"],
                          "atk_pid": atk["pokemon_id"], "def_pid": defender["pokemon_id"],
                          "atk_cp": atk["cp"], "def_cp": defender["cp"],
                          "atk_hp": ahp, "def_hp": dhp,
                          "atk_max": amax, "def_max": dmax, "type": btype,
                          "raid": is_raid, "friendly": friendly,
                          "lineup": lineup, "beaten": run["beaten"], "prestige_delta": 0,
                          # the team you picked, in order: the next healthy one
                          # comes in when the active attacker faints
                          "team": run["team"], "run_key": (user, gym_id),
                          "fainted": run.setdefault("fainted", []),
                          # the defender's first swing, after the 3-2-1 countdown
                          "def_next": now_ms + 3500,
                          "start": now_ms, "player": user}
    lvl, _xp = world.stats()
    me = _battle_participant(atk["pokemon_id"], atk["uid"], atk["cp"], ahp,
                             player_name(user), lvl, hp_max=amax,
                             reserve=_team_reserve(run["team"], atk["uid"],
                                                   defender["uid"], fresh=friendly,
                                                   fainted=run["fainted"]))
    # The DEFENDING trainer's level (a raid boss is not a person -- level -1 so
    # nobody mistakes "raid" for a real trainer who parked a Mewtwo in every gym).
    def_lvl = _member_level(defender)
    join = (pb.Writer()
            .uint(1, BA_PLAYER_JOIN)
            .int_(2, now_ms)
            .int_(3, 0)
            .fixed64(8, atk["uid"])                # fixed64 on the wire, like every action
            .message(9, me)                        # player_joined
            .to_bytes())
    log = (pb.Writer()
           .uint(1, BS_ACTIVE)
           .uint(2, btype)                         # <- was missing entirely
           .int_(3, now_ms)
           .message(4, join)
           .int_(5, now_ms).int_(6, now_ms + 180000)
           .to_bytes())
    return (pb.Writer()
            .uint(1, 1)                                        # SUCCESS
            .int_(2, now_ms)
            .int_(3, now_ms + 180000)
            .string(4, bid)
            .message(5, _battle_participant(defender["pokemon_id"], defender["uid"],
                                            defender["cp"], dhp,
                                            _member_name(defender), def_lvl,
                                            hp_max=dmax,
                                            avatar=_member_avatar(defender),
                                            member=None if is_raid else (gym_id, defender)))
            .message(6, log)
            .message(7, me)                                    # attacker
            .to_bytes())


def parse_attack_gym(msg):
    """AttackGymMessage { gym_id=1, battle_id=2, attack_actions=3 (repeated),
    last_retrieved_actions=4, player_latitude=5, player_longitude=6 }."""
    f = pb.decode(msg)
    gid = pb.get(f, 1, pb.WT_LEN)
    bid = pb.get(f, 2, pb.WT_LEN)
    actions = []
    for raw in pb.get_all(f, 3):
        if isinstance(raw, bytes):
            a = pb.decode(raw)
            actions.append({"type": pb.get(a, 1, pb.WT_VARINT) or 0,
                            "start": pb.get(a, 2, pb.WT_VARINT) or 0,
                            "duration": pb.get(a, 3, pb.WT_VARINT) or 0,
                            # active_pokemon_id (fixed64): who is out NOW
                            "active": pb.get(a, 8, pb.WT_64) or pb.get(a, 8, pb.WT_VARINT) or 0,
                            # target_pokemon_id (fixed64): who a SWAP brings in.
                            # TrySwap calls SubmitBattleAction(SWAP, current id, 0,
                            # NEW id) -- reading field 8 here left every manual
                            # swap pointing at the Pokemon already fighting.
                            "target": pb.get(a, 14, pb.WT_64) or pb.get(a, 14, pb.WT_VARINT) or 0})
    last = 0
    raw_last = pb.get(f, 4, pb.WT_LEN)
    if isinstance(raw_last, bytes):
        la = pb.decode(raw_last)
        last = pb.get(la, 2, pb.WT_VARINT) or 0
    return (gid.decode("utf-8", "replace") if isinstance(gid, bytes) else "",
            bid.decode("utf-8", "replace") if isinstance(bid, bytes) else "",
            actions, last)


def _action(kind, start_ms, duration, attacker_idx, target_idx,
            active_uid, target_uid, energy=0, dw_start=None, dw_end=None) -> bytes:
    # attacker_idx/target_idx index the battle's ATTACKING PLAYERS
    # (BattleResultsProto.Attackers is a repeated list, one entry per player in a
    # multi-attacker gym fight) -- they are NOT "me vs them". A solo battle has
    # exactly one entry, so anything other than 0 is out of range and the client
    # drops the action silently. WHO is acting comes from active_pokemon_id /
    # target_pokemon_id, which is how the defender is identified.
    """One BattleAction the client will replay.
    { Type=1, action_start_ms=2, duration_ms=3, energy_delta=5, attacker_index=6,
      target_index=7, active_pokemon_id=8, damage_windows_start=11,
      damage_windows_end=12, target_pokemon_id=14 }"""
    return (pb.Writer()
            .uint(1, kind)
            .int_(2, start_ms)
            .int_(3, duration)
            .int_(5, energy)
            .int_(6, attacker_idx)
            .int_(7, target_idx)
            .fixed64(8, active_uid)
            .int_(11, start_ms + (max(0, duration // 3) if dw_start is None
                                  else int(dw_start)))
            .int_(12, start_ms + (max(1, duration) if dw_end is None
                                  else int(dw_end)))
            .fixed64(14, target_uid)
            .to_bytes())


def build_attack_gym_response(gym_id, battle_id, actions, now_ms, last_seen=0) -> bytes:
    """AttackGymResponse { result=1, battle_log=2, battle_id=3,
    active_defender=4, active_attacker=5 }.

    This is a SYNC protocol, not a one-way report. The client tells us the moves it
    made and then waits for the server to hand back the authoritative list of
    actions -- its own, echoed, plus the defender hitting back -- which it replays
    as animation. Returning only a state (and no actions) is why it would take two
    taps and then sit there sending empty heartbeats."""
    import world
    b = world.BATTLES.get(battle_id)
    if not b:
        # The client keeps polling for a moment after a battle ends. Answering
        # without a battle_id made it log "AttackGymOutProto for mismatched
        # battleId"; echo the id back with a terminal log instead.
        done = (pb.Writer().uint(1, BS_VICTORY).uint(2, BT_NORMAL)
                .int_(3, now_ms).to_bytes())
        return (pb.Writer().uint(1, 1).message(2, done)
                .string(3, battle_id).to_bytes())

    if b.get("finished"):
        # The client polls a few more times before it tears the battle screen
        # down. Falling through re-ran the win logic on every one of those polls,
        # re-awarding the XP and re-emitting VICTORY -- report the settled state
        # and touch nothing.
        done = (pb.Writer().uint(1, b.get("end_state", BS_VICTORY))
                .uint(2, b.get("type", BT_NORMAL))
                .int_(3, now_ms)
                .int_(5, b["start"]).int_(6, b["start"] + 180000).to_bytes())
        return (pb.Writer().uint(1, 1).message(2, done)
                .string(3, battle_id)
                .message(4, _battle_pokemon_info(b["def_pid"], b["defender"],
                                                 b["def_cp"], max(0, b["def_hp"]),
                                                 hp_max=b.get("def_max"),
                                                 member=_def_member(b)))
                .message(5, _battle_pokemon_info(b["atk_pid"], b["attacker"],
                                                 b["atk_cp"], max(0, b["atk_hp"]),
                                                 energy=b.get("energy", 0),
                                                 hp_max=b.get("atk_max")))
                .to_bytes())

    # Fleeing: swiping out of a battle makes the client send a PLAYER_QUIT action.
    # It is not a loss -- no prestige swings either way, and your attacker does NOT
    # faint (it was never deployed, so its stored HP is untouched). Just settle the
    # battle as TIMED_OUT and echo a QUIT so the client tears the screen down
    # cleanly instead of polling a battle we've forgotten.
    if any(a["type"] == BA_QUIT for a in actions):
        b["finished"] = now_ms
        b["end_state"] = BS_TIMED_OUT
        for old, ob in list(world.BATTLES.items()):
            if ob.get("finished") and now_ms - ob["finished"] > 30000:
                world.BATTLES.pop(old, None)
        _RUNS.pop(b.get("run_key"), None)
        quit_act = _action(BA_QUIT, now_ms, 0, 0, 0, b["attacker"], b["defender"])
        lw = (pb.Writer().uint(1, BS_TIMED_OUT)
              .uint(2, b.get("type", BT_NORMAL))
              .int_(3, now_ms).int_(5, b["start"]).int_(6, b["start"] + 180000)
              .message(4, quit_act))
        return (pb.Writer()
                .uint(1, 1)                                    # SUCCESS
                .message(2, lw.to_bytes())
                .string(3, battle_id)
                .message(4, _battle_pokemon_info(b["def_pid"], b["defender"],
                                                 b["def_cp"], max(0, b["def_hp"]),
                                                 hp_max=b.get("def_max"),
                                                 member=_def_member(b)))
                .message(5, _battle_pokemon_info(b["atk_pid"], b["attacker"],
                                                 b["atk_cp"], max(0, b["atk_hp"]),
                                                 energy=b.get("energy", 0),
                                                 hp_max=b.get("atk_max")))
                .to_bytes())

    dmg_atk = _cfg.get("battles", "attack_damage", cast=int)
    dmg_special = _cfg.get("battles", "special_damage", cast=int)
    dmg_back = _cfg.get("battles", "defender_damage", cast=int)

    # How the 0.29/0.35 client runs a gym battle (read from its code, 2026-09-25):
    #   * It animates an action only if it can match it to a Pokemon, by
    #     attacker_index: your actions carry your player index (0 in a solo
    #     fight), the DEFENDER's carry -1 (BattleFrameObservableService.Update
    #     calls AssignNewPokemonActions(..., -1, enemy)). Everything used to go
    #     out as 0, so the defender never had an attack to animate -- and its
    #     swings were filed under YOU.
    #   * It skips an action that has already finished by the time it arrives
    #     (start + duration < now), so the defender's swings are sent AHEAD of
    #     time, as a plan, and their damage is booked once they have landed.
    #   * It works out damage itself with the real formula and only ever lets the
    #     server's HP pull a bar DOWN, so both sides must compute the same numbers
    #     (they do: same moves, IVs and cp_multiplier as the Pokemon we send).
    #   * Each defender is its own battle. Beating one ends the battle with a
    #     VICTORY whose BattleResults name next_defender_pokemon_id; the client
    #     then starts the next battle itself. Without results it sat on the battle
    #     screen forever.
    #   * When your Pokemon faints it swaps to whichever Pokemon the server now
    #     reports as active_attacker -- as long as that one was in the team it was
    #     given at PLAYER_JOIN (reserve_pokemon).
    ME, FOE = 0, -1                      # attacker_index values

    def _hit_mult(move_id, own_types, tgt_types):
        mt = _gd.MOVE_TYPES.get(move_id) if _gd else None
        if not mt:                                    # unknown move -> species approx
            return type_multiplier(own_types, tgt_types)
        stab = 1.25 if mt in (own_types or ()) else 1.0
        return _effectiveness(mt, tgt_types) * stab

    def _pair():
        """Hit sizes for the CURRENT attacker vs the CURRENT defender."""
        aq, ac = moves_for(b["atk_pid"], b["attacker"])
        dq, _dc = moves_for(b["def_pid"], b["defender"])
        at, dt = pokemon_types(b["atk_pid"]), pokemon_types(b["def_pid"])
        _cm = _gd.MOVES.get(ac) if _gd else None
        pow_factor = max(0.6, min(1.8, _cm[4] / 55.0)) if _cm else 1.0
        rq = _battle_damage(b["atk_pid"], b["attacker"], b["atk_cp"],
                            b["def_pid"], b["defender"], b["def_cp"], aq, at, dt)
        rs = _battle_damage(b["atk_pid"], b["attacker"], b["atk_cp"],
                            b["def_pid"], b["defender"], b["def_cp"], ac, at, dt)
        rb = _battle_damage(b["def_pid"], b["defender"], b["def_cp"],
                            b["atk_pid"], b["attacker"], b["atk_cp"], dq, dt, at)
        back = rb if rb is not None else max(1, round(dmg_back * _hit_mult(dq, dt, at)))
        return {"aq": aq, "ac": ac, "dq": dq,
                "quick": rq if rq is not None else max(1, round(dmg_atk * _hit_mult(aq, at, dt))),
                "special": rs if rs is not None else max(1, round(
                    dmg_special * _hit_mult(ac, at, dt) * pow_factor)),
                "back": back}


    log_actions = []
    pr = _pair()
    cursor = max(now_ms, int(last_seen) + 1, int(b.get("last_emit", 0)) + 1)
    tail = None
    state = BS_ACTIVE
    run = _RUNS.get(b.get("run_key"))
    if run:
        run["ts"] = now_ms
    b.setdefault("def_next", b["start"] + 3500)
    plan = b.setdefault("plan", [])          # the defender's swings, sent ahead
    dodges = b.setdefault("dodges", [])
    for a in actions:
        if a["type"] == BA_DODGE:
            ds = int(a.get("start") or 0) or cursor
            dodges.append((ds, ds + int(a["duration"] or 500)))
    del dodges[:-12]

    def _mark(end):
        nonlocal tail
        tail = end if tail is None else max(tail, end)

    keep = not b.get("friendly")        # training leaves no damage behind

    def _me(active=True):
        lvl, _x = world.stats()
        return _battle_participant(b["atk_pid"], b["attacker"], b["atk_cp"],
                                   max(0, int(b["atk_hp"])), player_name(b.get("player")),
                                   lvl, hp_max=b.get("atk_max"), active=active,
                                   reserve=_team_reserve(b.get("team", []), b["attacker"],
                                                         fresh=not keep,
                                                         fainted=b.get("fainted", ())))

    def _results(next_uid, xp, points, active=True):
        """BattleResults { gym_state=1, attackers=2, player_xp_awarded=3,
        next_defender_pokemon_id=4, gym_points_delta=5 }. attackers and
        player_xp_awarded are indexed by player -- the client reads entry 0 and
        throws if it is missing."""
        return (pb.Writer()
                .message(1, _gym_state_bytes(gym_id, now_ms))
                .message(2, _me(active))
                .int_(3, int(xp))
                .int_(4, int(next_uid or 0))
                .int_(5, int(points))
                .to_bytes())

    def _end_action(kind, t, results):
        return (pb.Writer().uint(1, kind).int_(2, t).int_(3, 0)
                .int_(6, ME).int_(7, FOE)
                .fixed64(8, b["attacker"]).message(10, results)
                .fixed64(14, b["defender"]).to_bytes())

    def _plan_until(limit):
        while b["def_next"] <= limit:
            ddur, ddws, ddwe, _de = move_timing(pr["dq"])
            t0 = int(b["def_next"])
            plan.append({"t0": t0, "dur": ddur, "dws": ddws, "dwe": ddwe,
                         "sent": False, "done": False})
            b["def_next"] = t0 + ddur + _random.randint(1500, 2500)

    def _defender_down(t):
        """The defender fainted at t: this battle is won. Returns the state."""
        log_actions.append(_action(BA_FAINT, t, 0, FOE, FOE, b["defender"], b["defender"]))
        plan[:] = [p for p in plan if p["done"]]      # its queued swings never happen
        import gymv2
        if gymv2.on():
            # Gym v2: no prestige. The beaten defender loses motivation, and one
            # beaten at 0 goes home (gymv2.on_defender_beaten); the gym is neutral
            # once nobody is left.
            signed = 0
            world.reset_gym_hp(gym_id, b["defender"])
            gone = gymv2.on_defender_beaten(gym_id, b["defender"], world.current().username, now_ms)
            b["gym_result"] = (world.gym_prestige(gym_id), world.gym_level(gym_id), int(gone))
        else:
            dp = world.prestige_for_defeat(b["atk_cp"], b["def_cp"], bool(b.get("friendly")))
            dp = int(dp * _cfg.get("gyms", "prestige_gain_mult" if b.get("friendly")
                                   else "prestige_loss_mult", cast=float))
            signed = dp if b.get("friendly") else -dp
            # The prestige: training raises the gym, attacking drains it, and at 0
            # add_prestige() sends everyone home so the winner can claim it. A defender
            # that is knocked out but keeps its slot is back at full health next fight
            # (it used to keep the 0 and face the next challenger on 1 HP).
            world.reset_gym_hp(gym_id, b["defender"])
            newp, lvl, ejected = world.add_prestige(gym_id, signed)
            b["gym_result"] = (newp, lvl, len(ejected))
        b["prestige_delta"] = signed
        b["beaten"].append(b["defender"])
        still = {m["uid"] for m in world.gym_members(gym_id)}
        # Never chain into a defender that shares an id with one of your own team:
        # that battle cannot start ("no Pokemon fit to fight") and the client
        # throws you out of the gym instead of showing the win.
        mine = set(b.get("team", ()))
        nxt = next((u for u in b.get("lineup", [])
                    if u not in b["beaten"] and u in still and u not in mine), None)
        # 2016 XP: each defender beaten pays train_xp (own team) or battle_xp,
        # and knocking out the last one of an enemy gym adds gym_win_xp.
        if b.get("friendly"):
            xp = (world.training_xp(b["atk_cp"], b["def_cp"])
                   if _cfg.get("battles", "train_xp_2016", cast=bool)
                   else _cfg.get("battles", "train_xp", cast=int))
        else:
            xp = _cfg.get("battles", "battle_xp", cast=int)
        if nxt is None and not b.get("friendly"):
            xp += _cfg.get("battles", "gym_win_xp", cast=int)
            # Beating every defender drains another 1,000 prestige (2016, after Nov 7).
            if not gymv2.on() and world.gym_prestige(gym_id) > 0:
                bonus = -int(world.GYM_CLEAR_BONUS * _cfg.get("gyms", "prestige_loss_mult", cast=float))
                newp, lvl, ejected = world.add_prestige(gym_id, bonus)
                b["gym_result"] = (newp, lvl, b["gym_result"][2] + len(ejected))
                signed += bonus
                b["prestige_delta"] = signed
        world.add_xp(xp)
        if nxt is None:
            world.battle_win_coins()
            # Ace Trainer (training your own team's gym) vs Battle Girl (taking
            # someone else's) -- scored from the REAL relationship.
            if b.get("friendly"):
                world.bump("battle_training_won")
                world.bump("battle_training_total")
            else:
                world.bump("battle_attack_won")
                world.bump("battle_attack_total")
            _RUNS.pop(b.get("run_key"), None)
        elif run:
            run["active"] = b["attacker"]
        b["next_defender"] = nxt
        log_actions.append(_end_action(BA_VICTORY, t, _results(nxt, _xp(xp), signed)))
        return BS_VICTORY

    def _swap_to(uid, t):
        nonlocal pr
        c = world.get_caught(uid)
        if not c:
            return False
        if keep:
            world.update_caught(b["attacker"], stamina=max(0, int(b["atk_hp"])))
        amax = _hp_for(c["cp"], c["pokemon_id"], c["uid"])
        b.update(attacker=c["uid"], atk_pid=c["pokemon_id"], atk_cp=c["cp"],
                 atk_hp=max(0, min(current_hp(c), amax)) if keep else amax,
                 atk_max=amax, energy=0)
        log_actions.append(_action(BA_SWAP, t, 1000, ME, FOE, c["uid"], b["defender"]))
        b["def_next"] = max(b["def_next"], t + 1500)
        if run:
            run["active"] = c["uid"]
        pr = _pair()
        return True

    def _attacker_down(t):
        """Your Pokemon fainted at t: next one in, or the battle is lost."""
        b["atk_hp"] = 0
        if keep:
            world.update_caught(b["attacker"], stamina=0)
        log_actions.append(_action(BA_FAINT, t, 0, ME, ME, b["attacker"], b["attacker"]))
        b.setdefault("fainted", []).append(b["attacker"])
        for u in b.get("team", []):
            if u == b["attacker"] or u in b["fainted"]:
                continue
            c = world.get_caught(u)
            if c and current_hp(c) > 0 and not world.is_deployed(u):
                _swap_to(u, t + 1000)
                return BS_ACTIVE
        if b.get("friendly"):
            world.bump("battle_training_total")
        else:
            world.bump("battle_attack_total")
        _RUNS.pop(b.get("run_key"), None)
        log_actions.append(_end_action(BA_DEFEAT, t, _results(0, 0, 0, active=False)))
        return BS_DEFEATED

    # Everything that happened, in the order it LANDED: the defender's swings once
    # they are safely past (a dodge is reported a beat after it happens, so give
    # it 800 ms to arrive), and your moves as the client reports them.
    _plan_until(now_ms + 2500)
    events = []
    for p in plan:
        land = p["t0"] + p["dwe"]
        if not p["done"] and land <= now_ms - 800:
            events.append((land, 0, p))
    for a in actions:
        kind = a["type"]
        start = int(a.get("start") or 0) or cursor
        a["_start"] = start
        if kind in (BA_ATTACK, BA_SPECIAL):
            move = pr["aq"] if kind == BA_ATTACK else pr["ac"]
            _d, dws, _e, _n = move_timing(move, int(a["duration"] or 700))
            events.append((start + dws, 1, a))
        elif kind in (BA_DODGE, BA_SWAP):
            events.append((start, 1, a))
    events.sort(key=lambda e: (e[0], e[1]))

    for when, who, ev in events:
        if state != BS_ACTIVE:
            break
        if who == 0:                                 # the defender's swing lands
            p = ev
            if p["done"]:
                continue
            p["done"] = True
            hit = pr["back"]
            lo, hi = p["t0"] + p["dws"], p["t0"] + p["dwe"]
            if any(ds <= hi and de >= lo for ds, de in dodges):
                hit = max(1, int(hit * 0.25))        # 2016: a dodge takes 75% off
            b["atk_hp"] -= hit
            b["energy"] = max(0, min(100, b.get("energy", 0) + hit // 2))
            if b["atk_hp"] <= 0:
                state = _attacker_down(when)
            continue
        a = ev
        kind, start = a["type"], a["_start"]
        if kind == BA_SWAP:
            want = a.get("target") or 0
            if not want or want == b["attacker"]:
                want = a.get("active") or 0
            c = world.get_caught(want) if want else None
            if (c and want != b["attacker"] and want in b.get("team", [])
                    and want not in b.get("fainted", ()) and current_hp(c) > 0):
                _swap_to(want, start)
            continue
        if kind == BA_DODGE:
            dur = int(a["duration"] or 500)
            log_actions.append(_action(kind, start, dur, ME, FOE, b["attacker"], b["defender"]))
            _mark(start + dur)
            continue
        move = pr["aq"] if kind == BA_ATTACK else pr["ac"]
        dur, dws, dwe, energy = move_timing(move, int(a["duration"] or 700))
        # Charged moves carry a negative energy_delta, so this drains on its own.
        b["energy"] = max(0, min(100, b.get("energy", 0) + energy))
        log_actions.append(_action(kind, start, dur, ME, FOE, b["attacker"], b["defender"],
                                   energy=energy, dw_start=dws, dw_end=dwe))
        _mark(start + dur)
        b["def_hp"] -= pr["quick"] if kind == BA_ATTACK else pr["special"]
        if b["def_hp"] <= 0 and not b.get("raid"):
            state = _defender_down(start + dwe)

    t = tail if tail is not None else cursor
    # Send the defender's upcoming swings (each once) so the client can play them.
    if state == BS_ACTIVE:
        for p in plan:
            if not p["sent"]:
                p["sent"] = True
                log_actions.append(_action(BA_ATTACK, p["t0"], p["dur"], FOE, ME,
                                           b["defender"], b["attacker"],
                                           dw_start=p["dws"], dw_end=p["dwe"]))
    del plan[:-8]

    # Keep the stored health in step with the battle on EVERY beat.
    b["atk_hp"] = max(0, min(int(b["atk_hp"]), int(b.get("atk_max") or 1)))
    b["def_hp"] = max(0, min(int(b["def_hp"]), int(b.get("def_max") or 1)))
    if keep:
        world.update_caught(b["attacker"], stamina=b["atk_hp"])
        if not b.get("raid") and b["def_hp"] > 0:
            world.set_gym_hp(gym_id, b["defender"], b["def_hp"])

    b["last_emit"] = t
    if state != BS_ACTIVE:
        b["finished"] = now_ms          # keep it briefly so late polls still match
        b["end_state"] = state
        for old, ob in list(world.BATTLES.items()):
            if ob.get("finished") and now_ms - ob["finished"] > 30000:
                world.BATTLES.pop(old, None)

    lw = (pb.Writer().uint(1, state)
          .uint(2, b.get("type", BT_NORMAL))
          .int_(3, now_ms).int_(5, b["start"]).int_(6, b["start"] + 180000))
    for a in log_actions:
        lw.message(4, a)
    return (pb.Writer()
            .uint(1, 1)                                        # SUCCESS
            .message(2, lw.to_bytes())
            .string(3, battle_id)
            .message(4, _battle_pokemon_info(b["def_pid"], b["defender"],
                                             b["def_cp"], max(0, b["def_hp"]),
                                             hp_max=b.get("def_max"),
                                             member=_def_member(b)))
            .message(5, _battle_pokemon_info(b["atk_pid"], b["attacker"],
                                             b["atk_cp"], max(0, b["atk_hp"]),
                                             energy=b.get("energy", 0),
                                             hp_max=b.get("atk_max")))
            .to_bytes())


def build_collect_daily_defender_bonus_response() -> bytes:
    """CollectDailyDefenderBonusResponse { result=1, currency_type=2 (repeated
    string), currency_awarded=3 (repeated int32), defenders_count=4 }.
    Result: 1=SUCCESS 2=FAILURE 3=TOO_SOON 4=NO_DEFENDERS.

    This is the shield button in the Shop. It pays coins + stardust for every gym
    you are currently defending, once a day. The two currency arrays are parallel:
    currency_type[i] names the currency, currency_awarded[i] is the amount."""
    import world
    result, coins, dust, gyms = world.collect_defender_bonus()
    w = pb.Writer().uint(1, result)
    if result == 1:                                   # SUCCESS -> report the payout
        w.string(2, "POKECOIN").string(2, "STARDUST")
        w.int_(3, coins).int_(3, dust)
    w.int_(4, gyms)
    return w.to_bytes()


# --------------------------------------------------------------- GYMS / ITEMS
# Appended to the trainer name on YOUR OWN defenders' gym profiles. The client
# (GymState.OnGymStateResponse, read from 0.29/0.35) marks a membership as "Me" when
# its trainer name EQUALS your player name, and hides Deploy whenever "Me" is set --
# the 2016 one-Pokemon-per-trainer rule. Here gyms grow by training and the slots are
# meant to be filled, so your own defenders carry this invisible zero-width space:
# same name on screen, no longer an exact match. It also keeps the battle client from
# taking your own defender for YOU when you train against it.
_OWN_DEFENDER_MARK = "​"


def _member_mine(m):
    import world
    return (not m.get("npc") and not m.get("raid")
            and m.get("owner") == getattr(world.current(), "username", None))


def _member_name(m, profile=True):
    """A defender's trainer name. names.trainer_color is YOUR colour, so it only goes on
    your own defenders; NPCs and other players keep plain names (their own [tags] still
    show). profile=False is the PokemonData.owner_name form: for your own Pokemon that
    must be EXACTLY your player name (the client shows a nickname only when it is)."""
    import world
    if _member_mine(m):
        name = player_name(world.current().username)
        return name + _OWN_DEFENDER_MARK if profile else name
    name = ((not m.get("npc") and world.owner_codename(m.get("owner")))
            or m.get("trainer") or "Trainer")
    return colortags.expand(name)


def _member_avatar(m):
    """The defending trainer's look (None = yours). Every defender used to wear the
    VIEWER's avatar, so a boy's Pokemon showed a girl to a girl looking at it."""
    import world
    if _member_mine(m):
        return None
    if m.get("npc") or m.get("raid"):
        return {}
    return world.owner_avatar(m.get("owner")) or dict(m.get("avatar") or {})


def _member_level(m):
    """The defending TRAINER's level -- not the level of whoever is looking."""
    import world
    if m.get("raid"):
        return -1
    if _member_mine(m):
        return world.stats()[0]
    if m.get("npc"):
        return int(m.get("level") or 0) or 5 + abs(hash(m.get("uid"))) % 20
    return world.owner_level(m.get("owner")) or int(m.get("level") or 0) or 1


def _def_member(b):
    """(fort_id, member) for a battle's defender, while it is still in the gym."""
    import world
    m = next((x for x in world.gym_members(b["gym"]) if x["uid"] == b["defender"]
              and not x.get("raid")), None)
    return (b["gym"], m) if m else None


def build_gym_membership(m, fort_id=None) -> bytes:
    """GymMembership { pokemon_data=1, trainer_public_profile=2 }.
    PlayerPublicProfile { name=1, level=2, avatar=3 }. We used to send only the
    Pokemon; a membership with no trainer attached is a likely null/index crash in
    the gym screen, so always include the owner."""
    import world
    profile = (pb.Writer()
               .string(1, _member_name(m))
               .int_(2, _member_level(m))
               .message(3, build_player_avatar(_member_avatar(m)))
               .to_bytes())
    # Merge the stored battle damage (healed forward to now) over the owner's own
    # record, so the gym screen shows the bar the next attacker will actually face
    # and still keeps nickname/IV detail for defenders that belong to this account.
    # Only YOUR defenders borrow your record: ids can repeat between trainers, so
    # someone else's defender picked up your Pokemon's nickname and health.
    extra = dict(world.get_caught(m["uid"]) or {}) if _member_mine(m) else {}
    extra["stamina"] = _defender_hp(m)[0]
    return (pb.Writer()
            .message(1, build_pokemon_data(m["pokemon_id"], m["uid"], m["cp"],
                                           extra=extra,
                                           member=(fort_id, m) if fort_id else None))
            .message(2, profile)
            .to_bytes())


def parse_gym_details(msg):
    """GetGymDetailsMessage { gym_id=1, player_latitude=2, player_longitude=3,
    gym_latitude=4, gym_longitude=5 }.

    NOTE this differs from FortDetailsMessage, where 2/3 ARE the fort's position.
    Reusing the fort parser here put the Gym's FortData at the PLAYER's coordinates,
    so the gym the client got back wasn't where the map said it was -- and it
    refused to open."""
    f = pb.decode(msg)
    gid = pb.get(f, 1, pb.WT_LEN)
    return (gid.decode("utf-8", "replace") if isinstance(gid, bytes) else "",
            _f64_to_double(pb.get(f, 4, pb.WT_64)),      # gym latitude
            _f64_to_double(pb.get(f, 5, pb.WT_64)))      # gym longitude


def build_gym_details_response(fort_id, lat, lng, now_ms) -> bytes:
    """GetGymDetailsResponse { gym_state=1, name=2, urls=3, result=4, description=5 }
    Result: 1=SUCCESS, 2=ERROR_NOT_IN_RANGE.
    GymState { fort_data=1, memberships=2 }; GymMembership { pokemon_data=1,
    trainer_public_profile=2 }. Without this the client can't open a Gym at all."""
    import world
    name = _PLACED_NAMES.get(fort_id) or GYM_NAMES[abs(hash(fort_id)) % len(GYM_NAMES)]
    if lat or lng:
        _GYM_POS[fort_id] = (lat, lng)
    fort = build_fort(fort_id, lat, lng, now_ms, is_gym=True)
    gs = pb.Writer().message(1, fort)
    for m in world.gym_members(fort_id):
        gs.message(2, build_gym_membership(m, fort_id))
    w = (pb.Writer()
         .message(1, gs.to_bytes())
         .string(2, colortags.fort(name, True, world.gym_team(fort_id))))
    w.string(3, _fort_image_url(fort_id))                 # urls = 3, never empty
    return (w
            .uint(4, 1)                                   # SUCCESS
            .to_bytes())                                  # no description (5): OSM has none


def parse_deploy(msg):
    """FortDeployPokemonMessage { fort_id=1, pokemon_id=2 fixed64, lat=3, lng=4 }."""
    f = pb.decode(msg)
    fid = pb.get(f, 1, pb.WT_LEN)
    return (fid.decode("utf-8", "replace") if isinstance(fid, bytes) else "",
            pb.get(f, 2, pb.WT_64) or 0)


def build_fort_deploy_response(fort_id, uid, lat, lng, now_ms) -> bytes:
    """FortDeployPokemonResponse { result=1, fort_details=2, pokemon_data=3, gym_state=4 }
    Result: 1=SUCCESS, 2=ALREADY_HAS_POKEMON, 4=FORT_IS_FULL, 5=NOT_IN_RANGE,
    6=PLAYER_HAS_NO_TEAM."""
    import world
    c = world.get_caught(uid)
    # Only a Pokemon at full health may defend (the client's deploy list already
    # filters on this; the server enforces it too).
    if c and current_hp(c) < max_hp(c["pokemon_id"], c["uid"], c.get("cp", 100)):
        return pb.Writer().uint(1, 7).to_bytes()          # ERROR_POKEMON_NOT_FULL_HP
    ok, why = world.deploy(fort_id, uid)
    if not ok:
        code = {"already deployed": 2, "held by another team": 3, "gym full": 4,
                "no team": 6,
                # gym v2 refusals have no 0.35 code; FORT_IS_FULL is the closest
                "same species": 4, "too many gyms": 4}.get(why, 5)
        return pb.Writer().uint(1, code).to_bytes()
    c = world.get_caught(uid) or {"pokemon_id": 1, "cp": 100}
    world.bump("pokemon_deployed")
    # The gym where the MAP has it: lat/lng here are the PLAYER's position, and a
    # GymState carrying those moved the gym under the trainer's feet. The gym's
    # own position was recorded when its details were opened (GET_GYM_DETAILS).
    return (pb.Writer()
            .uint(1, 1)                                   # SUCCESS
            .message(3, build_pokemon_data(c["pokemon_id"], uid, c["cp"]))
            .message(4, _gym_state_bytes(fort_id, now_ms))
            .to_bytes())


def parse_recycle(msg):
    """RecycleInventoryItemMessage { item_id=1, count=2 }."""
    f = pb.decode(msg)
    return pb.get(f, 1, pb.WT_VARINT) or 0, pb.get(f, 2, pb.WT_VARINT) or 0


def build_recycle_response(item_id, count) -> bytes:
    """RecycleInventoryItemResponse { result=1, new_count=2 }.
    Result: 1=SUCCESS, 2=ERROR_NOT_ENOUGH_COPIES. Lets you drop items from the bag."""
    import world
    if not world.take_item(item_id, count):
        return pb.Writer().uint(1, 2).to_bytes()
    remaining = dict(world.bag_items()).get(item_id, 0)
    return pb.Writer().uint(1, 1).int_(2, remaining).to_bytes()


def parse_level_up_rewards(msg):
    """LevelUpRewardsMessage { level = 1 } -- the level being claimed."""
    return pb.get(pb.decode(msg), 1, pb.WT_VARINT) or 0


# The 2016 level-up rewards ("Pogo in 2016" PDF, Level rewards; Pokemon GO Hub's
# July 2016 table). Per level: [(item, count), ...]. Levels 21-24, 26-29, 31-34 and
# 36-39 repeat their row.
_PB, _GB, _UB = 1, 2, 3
_POT, _SP, _HP, _MP, _REV, _MR, _RB = 101, 102, 103, 104, 201, 202, 701
_PREMIUM = lambda n: [(401, n), (301, n), (902, n), (501, n)]
LEVEL_REWARDS_2016 = {
    2: [(_PB, 15)], 3: [(_PB, 15)], 4: [(_PB, 15)],
    5: [(_PB, 20), (_POT, 20), (_REV, 10), (401, 1)],
    6: [(_PB, 15), (_POT, 10), (_REV, 5), (902, 1)],
    7: [(_PB, 15), (_POT, 10), (_REV, 5), (401, 1)],
    8: [(_PB, 15), (_POT, 10), (_REV, 5), (_RB, 10), (501, 1)],
    9: [(_PB, 15), (_POT, 10), (_REV, 5), (_RB, 3), (301, 1)],
    10: [(_PB, 15), (_SP, 10), (_REV, 10), (_RB, 10)] + _PREMIUM(1),
    11: [(_PB, 15), (_SP, 10), (_REV, 3), (_RB, 3)],
    12: [(_GB, 20), (_SP, 10), (_REV, 3), (_RB, 3)],
    13: [(_GB, 10), (_SP, 10), (_REV, 3), (_RB, 3)],
    14: [(_GB, 10), (_SP, 10), (_REV, 3), (_RB, 3)],
    15: [(_GB, 15), (_HP, 20), (_REV, 10), (_RB, 10)] + _PREMIUM(1),
    16: [(_GB, 10), (_HP, 10), (_REV, 5), (_RB, 5)],
    17: [(_GB, 10), (_HP, 10), (_REV, 5), (_RB, 5)],
    18: [(_GB, 10), (_HP, 10), (_REV, 5), (_RB, 5)],
    19: [(_GB, 15), (_HP, 10), (_REV, 5), (_RB, 5)],
    20: [(_UB, 20), (_HP, 20), (_REV, 20), (_RB, 20)] + _PREMIUM(2),
    21: [(_UB, 10), (_HP, 10), (_REV, 10), (_RB, 10)],
    25: [(_UB, 25), (_MP, 20), (_REV, 15), (_RB, 15)] + _PREMIUM(1),
    26: [(_UB, 10), (_MP, 15), (_REV, 10), (_RB, 15)],
    30: [(_UB, 30), (_MP, 20), (_MR, 20), (_RB, 20)] + _PREMIUM(3),
    31: [(_UB, 10), (_MP, 15), (_MR, 10), (_RB, 15)],
    35: [(_UB, 30), (_MP, 20), (_MR, 20), (_RB, 20), (401, 2), (301, 1), (902, 1), (501, 1)],
    36: [(_UB, 20), (_MP, 20), (_MR, 10), (_RB, 20)],
    40: [(_UB, 40), (_MP, 40), (_MR, 40), (_RB, 40)] + _PREMIUM(4),
}
LEVEL_UNLOCKS_2016 = {5: [_POT, _REV], 8: [_RB], 10: [_SP], 12: [_GB], 15: [_HP],
                      20: [_UB], 25: [_MP], 30: [_MR]}


def _level_rewards(level):
    """(items_awarded, items_unlocked) for reaching `level`: the real 2016 table up
    to 40 (LEVEL_REWARDS_2016); past 40 (progression.max_level) the level-36 row."""
    level = int(level)
    if level < 2:
        return [], []
    row = None
    for lv in range(min(level, 40), 1, -1):
        if lv in LEVEL_REWARDS_2016:
            row = LEVEL_REWARDS_2016[lv]
            break
    if level > 40:
        row = LEVEL_REWARDS_2016[36]
    return list(row or []), list(LEVEL_UNLOCKS_2016.get(level, []))


def build_level_up_rewards_response(level) -> bytes:
    """LevelUpRewardsResponse { result=1, items_awarded=2 (repeated ItemAward),
    items_unlocked=4 (repeated ItemId) }. Result: 1=SUCCESS, 2=AWARDED_ALREADY.

    The client asks on every boot AND when it levels up, so a level is paid out
    exactly ONCE (claim_level) and every later claim gets AWARDED_ALREADY -- without
    that it replays the level-up screen and re-hands the items on every launch."""
    import world
    # Only a level the trainer has actually REACHED: the level comes from the
    # client, and an unreached one used to pay out like any other.
    if (level <= 0 or level > world.stats()[0]
            or not world.claim_level(level)):             # atomic check+claim
        return pb.Writer().uint(1, 2).to_bytes()          # AWARDED_ALREADY
    awards, unlocked = _level_rewards(level)
    w = pb.Writer().uint(1, 1)
    for iid, cnt in awards:
        w.message(2, build_item_award(iid, cnt))
        world.add_item(iid, cnt)
    for iid in unlocked:
        w.uint(4, iid)                                    # items_unlocked (ItemId)
    return w.to_bytes()


LOOT_ITEM_IDS = {
    "poke_ball": 1, "great_ball": 2, "ultra_ball": 3, "master_ball": 4,
    "potion": 101, "super_potion": 102, "hyper_potion": 103, "max_potion": 104,
    "revive": 201, "max_revive": 202, "lucky_egg": 301, "incense": 401,
    "lure": 501, "razz_berry": 701,
}


def _roll_loot(rnd, table):
    """[(item_id, count)] from a {"name": {chance, min, max}} drop table. Bad
    entries are skipped rather than breaking the spin. The first entry always
    comes back first (even if it missed its roll, with count 0 -- the caller
    tops it up), so it can act as the filler item."""
    awards = []
    if not isinstance(table, dict):
        return awards
    for idx, (name, spec) in enumerate(table.items()):
        iid = LOOT_ITEM_IDS.get(str(name).strip().lower())
        if iid is None:
            try:
                iid = int(name)
            except (TypeError, ValueError):
                continue
        if not isinstance(spec, dict):
            continue
        try:
            chance = float(spec.get("chance", 1.0))
            lo = max(0, int(spec.get("min", 1)))
            hi = max(lo, int(spec.get("max", lo)))
        except (TypeError, ValueError):
            continue
        cnt = rnd.randint(lo, hi) if rnd.random() < chance else 0
        if cnt > 0 or not awards and idx == 0:
            awards.append((iid, cnt))
    return awards


def _pick_weighted(rnd, table, n):
    """n items, each drawn from the table using its chance as a weight.
    Returns [(item_id, count)] in table order."""
    ids, weights = [], []
    for name, spec in (table.items() if isinstance(table, dict) else ()):
        iid = LOOT_ITEM_IDS.get(str(name).strip().lower())
        if iid is None:
            try:
                iid = int(name)
            except (TypeError, ValueError):
                continue
        try:
            wt = float(spec.get("chance", 0)) if isinstance(spec, dict) else 0.0
        except (TypeError, ValueError):
            continue
        if wt > 0:
            ids.append(iid); weights.append(wt)
    if not ids or n <= 0:
        return []
    counts = {}
    for iid in rnd.choices(ids, weights=weights, k=n):
        counts[iid] = counts.get(iid, 0) + 1
    return [(iid, counts[iid]) for iid in ids if iid in counts]


def fort_search_refusal(fort_id, lat, lng, username):
    """Why a FORT_SEARCH from the game must not pay out, as a FortSearchResult
    (2 = OUT_OF_RANGE, 3 = IN_COOLDOWN_PERIOD), or 0 when it may.

    The stock client never asks for a stop that is purple, far away or not on
    its map, so nothing used to check -- and a scripted client could spin one
    stop (even a made-up id) over and over for items and XP."""
    import math
    import world
    pos = _FORT_LATLNG.get(fort_id)
    if pos is None:
        return 2                                   # not a stop any map reply carried
    _cd = world.spin_cooldown(fort_id)
    if _cd and _cd > int(time.time() * 1000):
        return 3
    me = (lat, lng) if (abs(lat) > 1e-6 or abs(lng) > 1e-6) else world.player_location(username)
    if me:
        reach = _cfg.get("distances", "fort_interaction_m", cast=float)
        d = math.hypot((me[0] - pos[0]) * 111_320.0,
                       (me[1] - pos[1]) * 111_320.0 * math.cos(math.radians(pos[0])))
        if d > reach * 2 + 50:                     # generous: GPS drift is not cheating
            return 2
    return 0


def build_fort_search_response(fort_id, now_ms) -> bytes:
    # FortSearchResponse { result=1 (SUCCESS=1), items_awarded=2, experience_awarded=5,
    #   cooldown_complete_timestamp_ms=6 }. ItemAward { item_id=1, item_count=2 }.
    import world
    rnd = _random.Random(hash(fort_id) ^ (now_ms // 300000))   # re-rolls per 5-min spin
    _lo = _cfg.get("pokestops", "min_items_per_spin", cast=int)
    _hi = max(_lo, _cfg.get("pokestops", "max_items_per_spin", cast=int))
    # Roll the configurable drop table (settings.json pokestops.loot). The first
    # entry is topped up at the end so the haul never comes to fewer than
    # min_items_per_spin items in total.
    if _cfg.get("pokestops", "loot_mode") == "weighted":
        # Real-game style: every item in the spin is its own pick, with the
        # chances used as weights (they don't have to add up to 1).
        awards = _pick_weighted(rnd, _cfg.get("pokestops", "loot"), rnd.randint(_lo, _hi))
    else:
        awards = _roll_loot(rnd, _cfg.get("pokestops", "loot"))
    if awards and _cfg.get("pokestops", "loot_mode") != "weighted":
        other = sum(c for _i, c in awards[1:])
        awards[0] = (awards[0][0], max(awards[0][1], _lo - other))
        awards = [(i, c) for i, c in awards if c > 0]
    # ...and trim back to the maximum, taking from the last entries first and
    # never dropping any award below one.
    total = sum(c for _i, c in awards)
    for i in range(len(awards) - 1, -1, -1):
        if total <= _hi:
            break
        iid, cnt = awards[i]
        take = min(cnt - 1, total - _hi)
        if take > 0:
            awards[i] = (iid, cnt - take)
            total -= take
    room = world.room_in_bag()
    if room <= 0:
        # FortSearchResult 4 = INVENTORY_FULL: the client says "your bag is full".
        return pb.Writer().uint(1, 4).to_bytes()
    if sum(c for _i, c in awards) > room:                       # partial haul
        trimmed, left = [], room
        for iid, cnt in awards:
            if left <= 0:
                break
            take = min(cnt, left)
            trimmed.append((iid, take)); left -= take
        awards = trimmed
    w = pb.Writer().uint(1, 1)                                  # result = SUCCESS
    eggs_got = 0
    if rnd.random() < _cfg.get("eggs", "drop_chance", cast=float):
        # 2 km eggs are common, 10 km rare -- same shape as the real drop table.
        _tw = _cfg.get("eggs", "tier_weights") or {}
        _weights = [max(0.0, float(_tw.get(str(int(t)), d)))
                    for t, d in zip(EGG_TIERS, (60, 30, 10))]
        if sum(_weights) <= 0:
            _weights = [60, 30, 10]
        tier = rnd.choices(EGG_TIERS, weights=_weights)[0]
        # No item award for the egg: item 901 is an INCUBATOR, not an egg, and
        # reporting it made the spin look like it handed out an incubator. The egg
        # itself arrives with the next inventory delta.
        if world.give_egg(tier):
            eggs_got = 1
    world.bump("poke_stop_visits")
    _s_xp, _s_dust, _s_items, _s_days, _s_seventh = world.daily_streak("spin")
    world.add_xp(_cfg.get("pokestops", "xp_per_spin", cast=int) + _s_xp)
    if _s_dust:
        world.add_stardust(_s_dust)
    if _s_xp or _s_dust:
        world.log_action({"kind": "daily", "what": "spin", "t": now_ms,
                          "days": _s_days, "xp": _s_xp, "dust": _s_dust})
    for _iid, _cnt in _s_items:                 # streak items ride along in the haul
        for _ in range(int(_cnt)):
            w.message(2, build_item_award(int(_iid), 1))
    for iid, cnt in awards:
        # One ItemAward per ITEM, each count 1, like the real server: the client
        # draws one bubble per award, so "Poke Ball x3" as a single award shows
        # up as just one item.
        for _ in range(cnt):
            w.message(2, build_item_award(iid, 1))
        # actually PUT them in the bag -- otherwise the spin animation shows a
        # Poke Ball but GET_INVENTORY never reports it and it's nowhere to be found
        world.add_item(iid, cnt)
    world.log_action({"kind": "fort", "fort_id": fort_id, "t": now_ms,
                      "items": [[int(i), int(c)] for i, c in awards],
                      "eggs": eggs_got})
    _cool = _cfg.get("pokestops", "cooldown_minutes", cast=float)
    _until = now_ms + int(_cool * 60_000)
    world.set_spin_cooldown(fort_id, _until)                   # map keeps it purple
    return (w.int_(5, _xp(_cfg.get("pokestops", "xp_per_spin", cast=int) + _s_xp))  # experience_awarded
             .int_(6, _until)                                  # cooldown (goes purple)
             .to_bytes())


def parse_fort_request(msg):
    """fort_id + lat/lng from a FortDetails/FortSearch message."""
    f = pb.decode(msg)
    fid = pb.get(f, 1, pb.WT_LEN)
    fid = fid.decode("utf-8", "replace") if isinstance(fid, bytes) else ""
    return fid, _f64_to_double(pb.get(f, 2, pb.WT_64)), _f64_to_double(pb.get(f, 3, pb.WT_64))


def build_map_cell(cell_id, now_ms, catchable=(), forts=(), wild=(),
                   spawn_points=(), nearby=()) -> bytes:
    # MapCell { s2_cell_id=1, current_timestamp_ms=2, forts=3, spawn_points=4,
    #   wild_pokemons=5, catchable_pokemons=10, nearby_pokemons=11 }
    # (field numbers VERIFIED against POGOProtos MapCell.proto)
    #
    # NOTE the x1000 on the timestamp. Despite the "_ms" name, the working
    # maierfelix/POGOServer sends `new Date().getTime() * 1e3` here (microseconds),
    # while leaving fort/pokemon last_modified_timestamp_ms in plain ms. Sending
    # plain ms makes the cell look ancient to the client, which then discards the
    # whole cell -- no forts, no Pokemon, nothing.
    w = pb.Writer().uint(1, cell_id).int_(2, now_ms * 1000)
    for f in forts:
        w.message(3, f)
    for sp in spawn_points:
        w.message(4, sp)
    for wp in wild:
        w.message(5, wp)
    for c in catchable:
        w.message(10, c)
    for nb in nearby:
        w.message(11, nb)
    return w.to_bytes()


def _cell_center(cid):
    try:
        c = s2sphere.CellId(cid)
        if c.level() == 15:
            ll = s2sphere.LatLng.from_point(s2sphere.Cell(c).get_center())
            return ll.lat().degrees, ll.lng().degrees
    except Exception:
        pass
    return None


_FORCE_POKEMON = int(os.environ.get("FORCE_POKEMON", "0"))   # spawn only this id (debug)
_PLACED_NAMES = {}      # fort_id -> user-given name (World Manager placements)
_PLACED_IMAGES = {}     # fort_id -> user-given photo (url or photos/ filename)

# A fort MUST come back with at least one image url: the gym screen indexes
# urls[0] and threw ArgumentOutOfRangeException ("Promise<T>.Then<T> threw an
# exception") when we sent an empty list for a photo-less gym. This image (the
# Bracky windsock, a JPEG) is served at /fortimg/_default.png whenever
# the user hasn't set their own picture.
DEFAULT_FORT_IMAGE = "_default.png"
_DEFAULT_PNG_B64 = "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"


# Drop your own image here to replace the built-in placeholder for every
# photo-less PokeStop/Gym: data/default_fort.png (PNG or JPG bytes). It is read
# fresh on each request, so a new file takes effect immediately -- no rebuild,
# no restart. Delete it to go back to the built-in default.
DEFAULT_FORT_FILE = datadir.path("default_fort.png")


def default_fort_png():
    """Bytes of the photo every photo-less PokeStop/Gym shows. Built in: the
    Bracky windsock (a JPEG, despite the historical name)."""
    import base64
    try:
        if os.path.isfile(DEFAULT_FORT_FILE):
            with open(DEFAULT_FORT_FILE, "rb") as fh:
                return fh.read()
    except OSError:
        pass
    return base64.b64decode(_DEFAULT_PNG_B64)


def image_content_type(data):
    """Sniff PNG vs JPEG from the bytes -- file names here can't be trusted."""
    return "image/png" if data[:8] == b"\x89PNG\r\n\x1a\n" else "image/jpeg"


def _fort_image_url(fort_id):
    img = _PLACED_IMAGES.get(fort_id) or DEFAULT_FORT_IMAGE
    if img.lower().startswith("http"):
        return img
    url = f"https://pgorelease.nianticlabs.com/fortimg/{img}"
    if img == DEFAULT_FORT_IMAGE:
        # Phones cache stop photos by URL, so a new default image would never
        # show on a phone that saw the old one. Tag the URL with the image's
        # checksum: a changed picture is a new URL. (The server ignores ?query.)
        import zlib
        url += "?v=%08x" % (zlib.crc32(default_fort_png()) & 0xFFFFFFFF)
    return url


def _event_cfg():
    """Live event settings (events.json), hot-reloaded. Falls back to defaults."""
    try:
        import events
        return events.get()
    except Exception:
        return {"species_mode": "all", "species_list": [25], "single_species": 25,
                "spawn_density": 6, "min_cp": 100, "max_cp": 1200}


# ------------------------------------------------- realistic spawn distribution
# A uniform randint(1,151) meant Mewtwo was as common as a Pidgey. These tiers
# reproduce the feel of a normal 2016 day: mostly city-trash Pokemon, occasional
# evolved ones, rare starters/pseudo-legendaries, and NO legendaries in the wild.
# (Legendary Hunt and the other presets still force them via species_mode.)
_LEGENDARY = {144, 145, 146, 150, 151}          # never spawn naturally
# The chase list: pseudo-legendaries and the genuine trophies. Kept scarce in
# EVERY biome (a biome shifts which commons dominate, it must not mint a Dratini).
_VERY_RARE = {83, 113, 115, 122, 128, 131, 132, 137,   # Farfetchd, Chansey,
              138, 139, 140, 141, 142, 143,            # Kangaskhan, MrMime, Tauros,
              147, 148, 149}                            # Ditto, Porygon, fossils,
                                                        # Aerodactyl, Snorlax, Lapras,
                                                        # Dratini line
_RARE = {1, 2, 3, 4, 5, 6, 7, 8, 9,             # starters + their lines
         63, 65, 68, 71, 76, 94, 97,
         123, 124, 125, 126, 127, 134, 135, 136}       # Scyther/Jynx/Electabuzz/
                                                        # Magmar/Pinsir, Eevee-evos
_UNCOMMON = {17, 20, 22, 24, 25, 26, 28, 30, 33, 36, 38, 40, 42, 44, 45, 47, 49,
             51, 53, 55, 57, 59, 61, 62, 64, 67, 70, 73, 75, 78, 80, 82, 85, 87,
             89, 91, 93, 99, 101, 103, 105, 106, 107, 108, 110, 112, 114, 117,
             119, 121, 130, 133}
# Biome boost ceilings per tier: a favoured biome can lift a species this many
# times its base rate at most, so trophies stay trophies even where their type
# is favoured (a very_rare is never boosted at all).
_BIOME_CAP = {"very_rare": 1, "rare": 2, "uncommon": 4, "common": 999}
_POOL = None
_POOL_KEY = None


# ---- 2016-accurate spawns (spawns.realistic_2016) --------------------------------
# Per-species spawn chance from the community datamine of the 2016 game
# (spawn_rates_2016.json): Pidgey ~16%, Rattata ~13% ... Lapras 0.006%, and 0 for
# the six that never spawned wild in 2016 (Ditto, the birds, Mewtwo, Mew).
_RATES_2016 = None


def _rates_2016():
    global _RATES_2016
    if _RATES_2016 is None:
        try:
            import json as _json, os as _os
            with open(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)),
                                    "spawn_rates_2016.json"), encoding="utf-8") as fh:
                _RATES_2016 = {int(k): float(v) for k, v in _json.load(fh)["rates"].items()}
        except Exception:
            _RATES_2016 = {}
    return _RATES_2016


def _realistic():
    return bool(_rates_2016()) and _cfg.get("spawns", "realistic_2016", cast=bool)


# 2016 regionals: each only spawned on its own continent.
_REGIONALS = {
    83:  "asia",           # Farfetch'd
    115: "australia",      # Kangaskhan
    122: "europe",         # Mr. Mime
    128: "north_america",  # Tauros
}


def _region_of(lat, lng):
    if lat is None or lng is None:
        return None
    if -50 <= lat <= -10 and 110 <= lng <= 180:
        return "australia"
    if 34 <= lat <= 72 and -25 <= lng <= 45:
        return "europe"
    if 5 <= lat <= 75 and 45 < lng <= 180:
        return "asia"
    if 7 <= lat <= 75 and -170 <= lng <= -50:
        return "north_america"
    return "other"


def _regional_ok(pid, lat, lng):
    want = _REGIONALS.get(int(pid))
    if not want or lat is None or lng is None:
        return True
    return _region_of(lat, lng) == want


def _tier_weights():
    """The rarity tier weights, tunable in settings.json (hot-reloaded)."""
    return {t: max(1, _cfg.get("spawns", f"weight_{t}", cast=int))
            for t in ("common", "uncommon", "rare", "very_rare")}


def _tier_of(pid):
    if _realistic():
        c = _rates_2016().get(int(pid), 0.0)
        return ("very_rare" if c < 0.05 else "rare" if c < 0.3 else
                "uncommon" if c < 1.0 else "common")
    return ("very_rare" if pid in _VERY_RARE else
            "rare" if pid in _RARE else
            "uncommon" if pid in _UNCOMMON else "common")


def _spawn_pool():
    """Weighted list of species for a 'normal day'. Rebuilt when the rarity
    weights or allow_legendaries change (both hot-reloaded)."""
    global _POOL, _POOL_KEY
    allow_leg = _cfg.get("spawns", "allow_legendaries", cast=bool)
    w = _tier_weights()
    key = (allow_leg, tuple(sorted(w.items())))
    key = key + (_realistic(),)
    if _POOL is None or _POOL_KEY != key:
        _POOL_KEY = key
        pool = []
        for pid in range(1, 152):
            if pid in _LEGENDARY and not allow_leg:
                continue
            if _realistic():
                c = _rates_2016().get(pid, 0.0)
                if c <= 0:
                    continue                    # never wild in 2016 (Ditto, legendaries)
                pool += [pid] * max(1, int(round(c * 100)))
            else:
                pool += [pid] * w[_tier_of(pid)]
        _POOL = pool
    return _POOL


# The base pool above, re-weighted for a biome: a species whose type the biome
# favours appears much more often, everything else keeps its normal low rate.
# Cached per (biome, allow_legendaries) since the tables never change at runtime.
_BIOME_POOLS = {}


def _biome(lat, lng):
    """The biome name at a location (see biomes.py)."""
    import biomes as _bio
    return _bio.biome_for(lat, lng, _cfg.get("spawns", "biome_size", cast=int))


def _biome_pool(biome, allow_leg):
    w = _tier_weights()
    key = (biome, allow_leg, tuple(sorted(w.items())), _realistic())
    pool = _BIOME_POOLS.get(key)
    if pool is not None:
        return pool
    import biomes as _bio
    boosts = _bio.type_boosts(biome)
    pool = []
    for pid in range(1, 152):
        if pid in _LEGENDARY and not allow_leg:
            continue
        tier = _tier_of(pid)
        # strongest boost among this species' one-or-two types (1 = not favoured)
        mult = 1
        for t in pokemon_types(pid):
            m = boosts.get(t, 1)
            if m > mult:
                mult = m
        # A biome shifts WHICH commons/uncommons dominate -- it must NOT turn a
        # rare into a common. Cap the boost hard for the scarce tiers (a very_rare
        # gets none) so Dratini stays a trophy by the water even though Water is
        # favoured there.
        mult = min(mult, _BIOME_CAP[tier])
        if _realistic():
            c = _rates_2016().get(pid, 0.0)
            if c <= 0:
                continue
            pool += [pid] * (max(1, int(round(c * 100))) * mult)
        else:
            pool += [pid] * (w[tier] * mult)
    _BIOME_POOLS[key] = pool or _spawn_pool()
    return _BIOME_POOLS[key]


# Weather (weather.py): the pool below, re-weighted so the weather's types spawn more.
# Cached per (pool, boosted types, strength); very rares are never boosted.
_WEATHER_POOLS = {}
import threading as _wx_threading
_PICK_LOC = _wx_threading.local()   # where the species being rolled spawns (for _pick_cp)


def _weather_pool(pool, lat, lng):
    try:
        import weather as _w
        types = _w.boosted_types(lat, lng)
    except Exception:
        return pool
    boost = _cfg.get("weather", "spawn_boost", cast=int)
    if not types or boost <= 1:
        return pool
    key = (id(pool), len(pool), tuple(sorted(types)), boost)
    wp = _WEATHER_POOLS.get(key)
    if wp is None:
        if len(_WEATHER_POOLS) > 64:
            _WEATHER_POOLS.clear()
        counts = {}
        for pid in pool:
            counts[pid] = counts.get(pid, 0) + 1
        wp = []
        for pid, n in counts.items():
            favoured = pid not in _VERY_RARE and any(t in types for t in pokemon_types(pid))
            wp += [pid] * (n * (boost if favoured else 1))
        _WEATHER_POOLS[key] = wp
    return wp


_POCKET_POOLS = {}
_EVENT_POOLS = {}


def _event_pool(pool):
    """An event's boost_species (Halloween: the Gastly, Zubat, Drowzee and Cubone lines)
    get boost_mult x their normal weight. Species the pool never had stay out -- so a
    biome keeps its flavour, and the 2016 rules (no wild Mewtwo) still hold."""
    try:
        import events
        species, mult = events.spawn_boost()
    except Exception:
        return pool
    if mult <= 1:
        return pool
    key = (id(pool), len(pool), tuple(sorted(species)), mult)
    ep = _EVENT_POOLS.get(key)
    if ep is None:
        if len(_EVENT_POOLS) > 64:
            _EVENT_POOLS.clear()
        ep = []
        for pid in pool:
            ep += [pid] * (mult if pid in species else 1)
        _EVENT_POOLS[key] = ep
    return ep


def _pocket_pool(pool, lat, lng):
    """In a rare pocket, rare/very rare species get extra weight in the pool."""
    boost = _cfg.get("spawns", "rare_pocket_boost", cast=int)
    if boost <= 1 or lat is None or lng is None:
        return pool
    try:
        import biomes as _bio
        if not _bio.rare_pocket(lat, lng, _cfg.get("spawns", "biome_size", cast=int),
                                _cfg.get("spawns", "rare_pocket_chance", cast=float)):
            return pool
    except Exception:
        return pool
    key = (id(pool), len(pool), boost)
    got = _POCKET_POOLS.get(key)
    if got is None:
        if len(_POCKET_POOLS) > 64:
            _POCKET_POOLS.clear()
        got = list(pool)
        for pid in set(pool):
            tier = _tier_of(pid)
            if tier in ("rare", "very_rare"):
                got += [pid] * (pool.count(pid) * (boost - 1) if pool.count(pid) else boost)
        _POCKET_POOLS[key] = got
    return got


def _pick_species(rnd, cfg=None, lat=None, lng=None, park=False):
    """Which Pokemon spawns here. Every path (nests, day/night re-rolls, biomes) is
    checked against 2016 regionals at the end, so a Tauros never leaks into Paris.
    park: a spawn point of a park stop, which may be a nest. Pass the STOP's
    (lat, lng) rather than True: its spawns scatter up to 120 m and could land in
    the next level-14 cell, splitting one park between two nest species (and
    disagreeing with the Hub's nest list, which keys on the stops)."""
    pid = _pick_species_any(rnd, cfg, lat, lng, park)
    if lat is None or lng is None or _FORCE_POKEMON:
        return pid
    c = cfg or _event_cfg()
    if c.get("species_mode", "all") != "all":
        return pid                              # an event picked it on purpose
    for _ in range(12):
        if _regional_ok(pid, lat, lng):
            return pid
        pid = _pick_species_any(rnd, cfg, lat, lng)
    return 16 if not _regional_ok(pid, lat, lng) else pid   # give up: a Pidgey


def _pick_species_any(rnd, cfg=None, lat=None, lng=None, park=False):
    """Which Pokemon spawns, honouring the event's species mode. In the normal
    'all' mode the spawn is flavoured by the biome at (lat, lng) when we know it,
    so different areas favour different Pokemon the way 2016's biomes did. An
    event that forces a species/list overrides the biome (a Pikachu event is a
    Pikachu event everywhere)."""
    # Every caller rolls the CP right after the species, so remember where this spawn
    # is: _pick_cp uses it to give weather-boosted Pokemon their extra CP.
    _PICK_LOC.value = (lat, lng) if lat is not None and lng is not None else None
    if _FORCE_POKEMON:
        return _FORCE_POKEMON
    c = cfg or _event_cfg()
    m = c.get("species_mode", "all")
    if m == "all" and gen2_ready():
        gs = float(_cfg.get("spawns", "gen2_share", cast=float) or 0)
        if gs > 0 and rnd.random() < gs:
            return gen2_pick(rnd)
    # Spotlight Hour / Community Day: boost_share of ALL spawns are the featured species,
    # whatever the biome (boost_mult alone only helps where the biome already had it).
    share = float(c.get("boost_share") or 0)
    if m == "all" and share > 0 and c.get("boost_species") and rnd.random() < share:
        return int(rnd.choice(list(c["boost_species"])))
    if m == "single":
        return int(c.get("single_species", 25))
    if m == "list":
        lst = c.get("species_list") or [25]
        return int(rnd.choice(lst))
    if lat is not None and lng is not None and _cfg.get("spawns", "biomes", cast=bool):
        try:
            import biomes as _bio
            allow_leg = _cfg.get("spawns", "allow_legendaries", cast=bool)
            now = int(time.time() * 1000)
            # NEST: parks spawn mostly one species, rotating on a cycle -- where
            # the real game put its nests.
            if _cfg.get("spawns", "nests", cast=bool):
                # Inside a real park outline (parks.py) the spawn rolls that
                # park's species; without park data, near a park-named stop.
                import nests as _nests
                nest = _nests.species_at(
                    lat, lng, park if isinstance(park, tuple) else
                    ((lat, lng) if park else None), now)
                if nest and rnd.random() < _cfg.get("spawns", "nest_chance", cast=float):
                    return int(nest)
            # The older model: whole ~3 km regions as nests. Off by default.
            if _cfg.get("spawns", "region_nests", cast=bool):
                nest = _bio.nest_species(
                    lat, lng, now, _cfg.get("spawns", "biome_size", cast=int),
                    _cfg.get("spawns", "nest_rotation_days", cast=int))
                if nest and rnd.random() < _cfg.get("spawns", "nest_chance", cast=float):
                    return int(nest)
            pool = _event_pool(_pocket_pool(_weather_pool(_biome_pool(_biome(lat, lng), allow_leg),
                                                          lat, lng), lat, lng))
            pid = int(rnd.choice(pool))
            for _ in range(8):                  # 2016 regionals stay on their continent
                if _regional_ok(pid, lat, lng):
                    break
                pid = int(rnd.choice(pool))
            # DAY/NIGHT: shy away from wrong-time species so nocturnal Pokemon
            # (Zubat, ghosts, ...) really are a night thing and vice versa.
            if _cfg.get("spawns", "day_night", cast=bool):
                wrong = (_bio.DAY_SPECIES if _bio.is_night(now, lng)
                         else _bio.NIGHT_SPECIES)
                if pid in wrong and rnd.random() < 0.6:
                    pid = int(rnd.choice(pool))
            return pid
        except Exception:
            pass                       # biomes unavailable: fall back to the flat pool
    if lat is not None and lng is not None:
        pool = _event_pool(_weather_pool(_spawn_pool(), lat, lng))
        pid = int(rnd.choice(pool))
        for _ in range(8):                      # 2016 regionals stay on their continent
            if _regional_ok(pid, lat, lng):
                break
            pid = int(rnd.choice(pool))
        return pid
    return int(rnd.choice(_event_pool(_spawn_pool())))


def _wild_cp_2016(rnd, pid):
    """2016 rule: a wild Pokemon's level is random from 1 up to your trainer level,
    capped at 30, and its CP comes from the real formula (base stats + IVs + level)."""
    st = _gd.STATS.get(int(pid)) if _gd else None
    if not st or not (_gd and _gd.CPM):
        return None
    try:
        import world
        trainer = int(world.stats()[0])
    except Exception:
        trainer = 30
    cap = max(1, min(30, trainer))
    level = rnd.randint(1, cap)
    cpm = _gd.CPM[min(len(_gd.CPM), level) - 1]
    a, d, s = st
    ia, idf, ist = rnd.randint(0, 15), rnd.randint(0, 15), rnd.randint(0, 15)
    cp = int((a + ia) * _math.sqrt(d + idf) * _math.sqrt(s + ist) * cpm * cpm / 10)
    return max(10, cp)


def _pick_cp(rnd, cfg=None, pid=None):
    c = cfg or _event_cfg()
    # Normal days use the 2016 level rule; an event keeps its own CP range.
    if (pid and _realistic() and c.get("event_name", "Normal") == "Normal"
            and not c.get("scheduled")):
        v = _wild_cp_2016(rnd, pid)
        if v is not None:
            return v
    lo = int(c.get("min_cp", _cfg.get("spawns", "min_cp", cast=int)))
    hi = int(c.get("max_cp", _cfg.get("spawns", "max_cp", cast=int)))
    if lo > hi:
        lo, hi = hi, lo
    # A wild Pokemon can't be stronger than its species can actually reach -- so a
    # Caterpie tops out around 444 CP, not the flat map max. Events that hand out
    # deliberately overpowered Pokemon set allow_overcap to bypass this.
    if (pid and not c.get("allow_overcap")
            and _cfg.get("spawns", "cap_cp_to_species", cast=bool)):
        cap = int(_max_reachable_cp(pid))
        if cap > 0:
            hi = min(hi, cap)
            lo = min(lo, hi)
    v = rnd.randint(lo, hi)
    # Weather boost: a wild Pokemon of the weather's type rolls higher CP (the real
    # 2017 game raised its level), still capped at what the species can reach.
    loc = getattr(_PICK_LOC, "value", None)
    if pid and loc and not c.get("allow_overcap"):
        try:
            import weather as _w
            if _w.is_boosted(pid, loc[0], loc[1]):
                v = int(v * (1 + _cfg.get("weather", "cp_boost_percent", cast=float) / 100.0))
                if _cfg.get("spawns", "cap_cp_to_species", cast=bool):
                    cap = int(_max_reachable_cp(pid))
                    if cap > 0:
                        v = min(v, cap)
        except Exception:
            pass
    return v
# Wild Pokemon rotate on a fixed clock: every SPAWN_WINDOW_MIN minutes the whole
# map re-rolls. Spawn ids/species are seeded from (cell, window), so a spawn lasts
# exactly one window and then a fresh set appears -- and a Pokemon you caught can
# be suppressed for the rest of its window instead of reappearing next refresh.
def _spawn_window_min():
    return _cfg.get("spawns", "refresh_minutes", env="SPAWN_WINDOW_MIN", cast=float)
def _near_player():
    return _cfg.get("spawns", "how_many_near_you", env="NEAR_PLAYER", cast=int)


def _config_generation():
    """Changes whenever events.json / settings.json / places.json is saved. Mixed
    into the spawn seed so editing a setting re-rolls the wild Pokemon IMMEDIATELY
    instead of waiting up to refresh_minutes for the next window."""
    gen = 0
    try:
        import events as _e, settings as _s, places as _p
        for f in (_e.EVENTS_FILE, _s.SETTINGS_FILE, _p.PLACES_FILE):
            try:
                gen ^= int(os.path.getmtime(f))
            except OSError:
                pass
    except Exception:
        pass
    return gen


def _stable_hash(s):
    """A hash that is the same after a restart (Python's hash() of a str is not)."""
    import zlib
    return zlib.crc32(str(s).encode("utf-8")) * 0x9E3779B1 & ((1 << 62) - 1)


def _window(now_ms):
    """(index of the current spawn window, ms at which it ends).

    The index also folds in a config generation, so a settings change re-rolls
    spawns straight away; the END time stays on the real clock so the client's
    despawn timers remain honest."""
    span = max(60_000, int(_spawn_window_min() * 60_000))
    idx = now_ms // span
    return (idx ^ (_config_generation() << 20)), (idx + 1) * span        # wild mons clustered on the trainer
                                                             # (real spawns are sparse; a huge
                                                             #  cluster looks bogus to the client)


_L17_CACHE = {}


def _l17_centres(cid15):
    """The 16 level-17 child centres of a level-15 cell, worked out once.

    Deriving these from s2sphere on every map refresh was one of the biggest
    remaining costs -- and the same handful of cells come round again and again
    as you walk, so caching them removes nearly all of it.
    """
    got = _L17_CACHE.get(cid15)
    if got is None:
        got = []
        try:
            c15 = s2sphere.CellId(cid15)
            if c15.level() == 15:
                for c16 in c15.children():
                    for c17 in c16.children():
                        ll = s2sphere.LatLng.from_point(
                            s2sphere.Cell(c17).get_center())
                        got.append((c17.id(), ll.lat().degrees, ll.lng().degrees))
        except Exception:
            got = []
        if len(_L17_CACHE) > 4000:          # bounded; walking can't grow it forever
            _L17_CACHE.clear()
        _L17_CACHE[cid15] = got
    return got


# Incense Pokemon: encounter id -> (lat, lng, expires_ms, appeared_ms), fixed where
# and when each first appeared.
_INCENSE_POS = {}
# (trainer, incense item, applied_ms) -> (lat, lng, ms): where the trainer stood, and
# when, as the last Pokemon of that Incense appeared (or it was lit). The next one needs
# them to have walked boosts.incense_walk_m away from here -- or to have waited
# boosts.incense_still_seconds.
_INCENSE_ANCHOR = {}


def _incense_spawns(lat, lng, now):
    """The current trainer's live incense Pokemon: at most one per
    boosts.incense_spawn_seconds while an Incense (or Shiny Incense) burns, each fleeing
    incense_spawn_life_seconds after it appears.

    Walking brings them fastest: a new one appears once the trainer is
    boosts.incense_walk_m from where the previous one appeared (or where the Incense
    was lit). Standing still they come every boosts.incense_still_seconds instead, like
    the real game's slow trickle (0 = walking only). It used to be walking ONLY, so an
    Incense lit at home burned its whole 30 minutes without bringing one.

    A spawn's place is fixed when it first appears -- beside (lat, lng), the trainer's
    position then -- so walking on leaves it behind like a real one. Both
    GET_MAP_OBJECTS and GET_INCENSE_POKEMON call this. It used to live only in the map
    builder, and only on the pass for the trainer's own cell: the 0.35 client mostly
    asks for ONE cell per refresh (often not the one you stand in) and can go minutes
    without asking at all, so an Incense routinely burned without bringing anything.
    GET_INCENSE_POKEMON rides on every request, so it now creates them too."""
    import world as _world
    import shiny as _shiny
    have_fix = abs(lat) > 0.5 or abs(lng) > 0.5       # (0,0)-ish: it'd land in the sea
    _every = max(5, _cfg.get("boosts", "incense_spawn_seconds", cast=int)) * 1000
    _life = max(10, _cfg.get("boosts", "incense_spawn_life_seconds", cast=int)) * 1000
    _walk = max(0.0, _cfg.get("boosts", "incense_walk_m", cast=float))
    _still = max(0, _cfg.get("boosts", "incense_still_seconds", cast=int)) * 1000
    _ev = _event_cfg()
    user = getattr(_world.current(), "username", "")
    coslat = max(0.2, _math.cos(_math.radians(lat)))
    out = []
    for inc in _world.applied_items():
        item = int(inc.get("item", 0))
        if item not in (ITEM_INCENSE, _world.SHINY_INCENSE_BAG_ITEM, _world.SHINY_INCENSE_ITEM):
            continue
        t0 = int(inc["applied_ms"])
        last = (min(now, int(inc["expires_ms"]) - 1) - t0) // _every
        # A slot's Pokemon may appear any time during its own slot and then lives
        # _life from THEN, so look back one slot + one lifetime.
        first = max(0, (now - _every - _life - t0) // _every)
        akey = (user, item, t0)
        if have_fix and akey not in _INCENSE_ANCHOR:
            if len(_INCENSE_ANCHOR) > 200:
                _INCENSE_ANCHOR.clear()
            # The first one comes with the first request after lighting it: something
            # to see straight away, instead of a wait that looks like a dud.
            _INCENSE_ANCHOR[akey] = (lat, lng, t0 - _still)
        for k in range(int(first), int(last) + 1):
            eid = (_stable_hash(("inc", item, t0, k)) ^ 0x1CE45E) & ((1 << 62) - 1)
            pos = _INCENSE_POS.get(eid)
            if pos is None:
                slot = t0 + k * _every
                if not have_fix or not (slot <= now < slot + _every):
                    continue
                if _walk > 0:
                    anc = _INCENSE_ANCHOR.get(akey) or (lat, lng, t0 - _still)
                    walked = _math.hypot((lat - anc[0]) * 111320.0,
                                         (lng - anc[1]) * 111320.0 * coslat)
                    waited = _still > 0 and now - anc[2] >= _still
                    if walked > 1000.0 and not waited:   # a teleport, not a walk
                        _INCENSE_ANCHOR[akey] = (lat, lng, anc[2])
                        continue
                    if walked < _walk and not waited:
                        continue
                _INCENSE_ANCHOR[akey] = (lat, lng, now)
                r = _random.Random(eid & 0x7FFFFFFF)
                ang = r.uniform(0, 2 * _math.pi)
                r_max = max(1.0, _cfg.get("boosts", "incense_spawn_distance_m", cast=float))
                dist = min(1.0, r_max) + r.random() * max(0.0, r_max - 1.0)
                pos = (lat + (dist * _math.cos(ang)) / 111320.0,
                       lng + (dist * _math.sin(ang)) / (111320.0 * coslat),
                       now + _life, now)
                if len(_INCENSE_POS) > 500:
                    for _k in [_k for _k, _v in _INCENSE_POS.items() if _v[2] < now]:
                        _INCENSE_POS.pop(_k, None)
                _INCENSE_POS[eid] = pos
            born, gone = pos[3], pos[2]
            if not (born <= now < gone) or _world.is_despawned(eid):
                continue
            dl, dn = pos[0], pos[1]
            r = _random.Random((eid >> 3) & 0x7FFFFFFF)
            pid = _pick_species(r, _ev, dl, dn)
            cp = _pick_cp(r, _ev, pid)
            if item != ITEM_INCENSE:
                # never worse than an ordinary spawn (charm / event bonus included)
                _shiny.set_rate(eid, max(_cfg.get("shiny", "incense_spawn_rate", cast=float),
                                         _shiny.effective_rate()))
            sid = _hex_id((eid, "inc"), 11)
            _world.remember_spawn(eid, pid, dl, dn, cp, sid, gone)
            s = {"born": born, "eid": eid, "pid": pid, "cp": cp,
                 "lat": dl, "lng": dn, "sid": sid, "gone": gone}
            out.append(s)
    return out


def build_get_map_objects_response(cell_ids, lat, lng) -> bytes:
    # GetMapObjectsResponse { map_cells=1, status=2 (1=SUCCESS), time_of_day=3 (1=DAY) }
    now = int(time.time() * 1000)
    # Everything in this batch belongs to the current spawn window and dies with it,
    # so the client's timers agree with when we actually re-roll.
    _win, _win_end = _window(now)
    expire = _win_end
    SPAWN_MS = max(60_000, _win_end - now)
    have_fix = abs(lat) > 1e-6 or abs(lng) > 1e-6

    # Answer with EXACTLY the cells the client asked for, in the SAME ORDER. The
    # client pairs cell_id[i] with since_timestamp_ms[i] in its request, so it treats
    # the response cell list positionally -- re-sorting them or appending extra cells
    # (which we used to do) desynchronises that mapping and the client silently drops
    # the whole batch. Only synthesise cells if it asked for none.
    cells = list(dict.fromkeys(cell_ids))          # requested cells (dedup, in order)
    if not cells and have_fix:
        pc = s2sphere.CellId.from_lat_lng(
            s2sphere.LatLng.from_degrees(lat, lng)).parent(15)
        cells = [pc.id()]
        try:
            cells += [n.id() for n in pc.get_edge_neighbors()]
        except Exception:
            pass

    # Which of the REQUESTED cells holds the player (that's where the dense cluster
    # goes). Prefer the exact level-15 parent; fall back to the nearest requested cell
    # so the trainer always has Pokemon at their feet even if the client's cell list
    # lags behind the GPS.
    player_cell = None
    if have_fix and cells:
        pid_cell = s2sphere.CellId.from_lat_lng(
            s2sphere.LatLng.from_degrees(lat, lng)).parent(15).id()
        if pid_cell in cells:
            player_cell = pid_cell
        else:
            def _cdist(cid):
                c = _cell_center(cid)
                return (c[0] - lat) ** 2 + (c[1] - lng) ** 2 if c else 9e9
            player_cell = min(cells, key=_cdist)

    # Per-request safety caps: the density settings are PER CELL and the client
    # asks for several cells at once, so a generous value multiplies quickly.
    # Without a ceiling one refresh can build a batch the client drops outright.
    MAX_FORTS = max(1, _cfg.get("pokestops", "max_per_request", cast=int))
    MAX_WILD = max(1, _cfg.get("spawns", "max_per_request", cast=int))
    _per_cell = max(0, _cfg.get("spawns", "per_l15_cell", cast=int))

    # live event settings drive species / CP / how many spawn around the trainer
    _ev = _event_cfg()
    _near_n = max(0, min(60, int(_ev.get("spawn_density", _near_player()))))

    # Hand-placed objects from the World Manager (places.json), bucketed by the
    # level-15 cell they fall in so they only ship with the cell that owns them.
    import places as _places
    _pl = _places.get()
    # OSM-sourced forts (real businesses/parks/etc., off-road) join the hand-placed
    # ones and render identically. When we have any, the procedural cell-centre forts
    # (which can land in the middle of a road) are turned OFF -- that's the point.
    # OSM forts come pre-bucketed by level-15 cell (pois.forts_by_cell, built once per
    # file change). We only pull the cells THIS request asks for, so a file with
    # millions of forts costs the same per request as one with a few hundred.
    _osm_by_cell = {}
    try:
        if _cfg.get("pokestops", "use_osm", cast=bool):
            import pois as _pois
            _osm_by_cell = _pois.forts_by_cell()
    except Exception:
        _osm_by_cell = {}
    _osm_any = bool(_osm_by_cell)
    _placed_forts, _placed_spawns = {}, {}
    # Hand-placed forts (few) are bucketed in full...
    for _f in _pl["forts"]:
        try:
            _c = s2sphere.CellId.from_lat_lng(
                s2sphere.LatLng.from_degrees(_f["lat"], _f["lng"])).parent(15).id()
        except Exception:
            continue
        _placed_forts.setdefault(_c, []).append(_f)
    # ...then the OSM index tops up only the requested cells.
    for _cid_osm in cells:
        _bucket = _osm_by_cell.get(_cid_osm)
        if _bucket:
            _placed_forts.setdefault(_cid_osm, []).extend(_bucket)
    for _s in _pl["spawns"]:
        try:
            _c = s2sphere.CellId.from_lat_lng(
                s2sphere.LatLng.from_degrees(_s["lat"], _s["lng"])).parent(15).id()
        except Exception:
            continue
        _placed_spawns.setdefault(_c, []).append(_s)
    # Real OSM forts win over procedural ones: no random road-centre stops when we
    # have actual places to put them.
    _proc_forts = _pl["procedural_forts"] and not _osm_any
    _proc_spawns = _pl["procedural_spawns"]

    # Lured stops, and where each fort sits, so the lure cluster lands on it. Built
    # only from the forts actually in play this request (hand-placed + requested cells).
    _lured = _world.lured_forts()
    _fort_pos = {}
    for _flist in _placed_forts.values():
        for _f in _flist:
            _gym = _f.get("kind") == "gym"
            _fort_pos[f"{_hex_id(_f['id'])}.{16 if _gym else 11}"] = (_f["lat"], _f["lng"])
    if _lured:
        for _cid2 in cells:
            for _kid, _kla, _kln in _l17_centres(_cid2):
                _fort_pos.setdefault(f"{_hex_id(_kid)}.11", (_kla, _kln))

    def _cell_of(la, ln):
        try:
            return s2sphere.CellId.from_lat_lng(
                s2sphere.LatLng.from_degrees(la, ln)).parent(15).id()
        except Exception:
            return None

    # Spread the wild-Pokemon budget by DISTANCE. Filling far-away cells first
    # and then hitting the cap left the player surrounded by nothing, and handing
    # the client 180+ Pokemon at once is what makes a 2016 phone fall over. The
    # cells you can actually walk to get the full density; the rest get a taste.
    # Hard radius: cells whose centre is further than spawns.radius_m get NO wild
    # Pokemon. The client asks for a 3x3-ish block of level-15 cells (~900m across)
    # and most of that you will never walk to, so filling it is pure payload -- which
    # is what breaks a map refresh over a VPN on cellular, where login and RPC are
    # fine but the big batch never lands. 0 disables the filter.
    #
    # The cell is still EMITTED, just empty: the client pairs cell_id[i] with
    # since_timestamp_ms[i] positionally, so dropping a cell from the response
    # desynchronises that mapping and it silently discards the whole batch.
    _radius_m = max(0.0, _cfg.get("spawns", "radius_m", cast=float))

    def _cell_dist_m(cid):
        c = _cell_center(cid)
        if not c:
            return 9e9
        dy = (c[0] - lat) * 111320.0
        dx = (c[1] - lng) * 111320.0 * max(0.2, _math.cos(_math.radians(lat)))
        return _math.hypot(dx, dy)

    _budget = {}
    if cells:
        def _cdist2(cid):
            c = _cell_center(cid)
            return ((c[0] - lat) ** 2 + (c[1] - lng) ** 2) if c else 9e9
        _ranked = sorted(cells, key=_cdist2)
        _left = MAX_WILD
        for _rank, _cid3 in enumerate(_ranked):
            if _rank == 0:
                _share = _per_cell                       # the cell you stand in
            elif _rank <= 4:
                _share = max(1, _per_cell // 2)          # the ring around you
            else:
                _share = max(1, _per_cell // 4)          # distant scenery
            # Out of range: keep the cell, drop its contents. Never the cell you
            # stand in -- a fix that lands just outside a boundary must not empty
            # the ground under your feet.
            if _radius_m and have_fix and _rank > 0 and _cell_dist_m(_cid3) > _radius_m:
                _share = 0
            _share = min(_share, max(0, _left))
            _budget[_cid3] = _share
            _left -= _share

    # Sightings (the nearby panel): every wild Pokemon within sightings_radius_m
    # of the TRAINER, at its REAL distance, with its encounter id. It used to get
    # a made-up constant (120m, 20m, ...) or the distance from its PokeStop, and
    # every Pokemon in every requested cell was listed however far away it was.
    try:
        _sight_r = float(_cfg.get("spawns", "sightings_radius_m", cast=float))
    except Exception:
        _sight_r = 200.0
    _coslat = max(0.2, _math.cos(_math.radians(lat)))

    def _sight(lst, pid, plat, plng, eid):
        if not have_fix:
            return
        d = _math.hypot((plat - lat) * 111320.0, (plng - lng) * 111320.0 * _coslat)
        if d <= _sight_r:
            lst.append(build_nearby_pokemon(pid, d, eid))

    # Spawn points around each stop. Parks get park_spawn_multiplier times as many,
    # spread over a wider area, because in the real game that is where the spawns
    # are. Stops further than radius_m from the trainer get none: the per-refresh
    # cap is small, and spending it on stops half a kilometre away left the ground
    # under your feet empty.
    _ps_base = max(0, _cfg.get("spawns", "per_stop", cast=int))
    _park_mult = max(1, _cfg.get("spawns", "park_spawn_multiplier", cast=int))

    def _stop_points(sf):
        return _ps_base * (_park_mult if sf.get("park") else 1)

    def _stop_in_range(sf):
        if not (_radius_m and have_fix):
            return True
        return _math.hypot((sf["lat"] - lat) * 111320.0,
                           (sf["lng"] - lng) * 111320.0 * _coslat) <= _radius_m + 60.0

    w = pb.Writer()
    # 2016 timing: pick ONE set of stop spawns for the whole refresh, earliest
    # appearance first, up to the cap. Choosing per stop in map order made spawns
    # blink in and out whenever a new one appeared nearer the front of the list;
    # this way a Pokemon on screen stays until it despawns and newcomers take slots
    # that free up. (Must mirror the per-stop loop's RNG draws exactly.)
    _stop_pick = None
    _stops_here = False
    if (_proc_spawns and _cfg.get("spawns", "realistic_2016", cast=bool)
            and _cfg.get("spawns", "hourly_spawn_points", cast=bool)):
        # Crowded areas have far more spawn points than the map cap can show. About
        # a quarter of points are up at any moment, so keep just enough of them that
        # the ones up fit the cap -- then each spawn is visible for its whole 15
        # minutes instead of only once older ones free a slot. Which points survive
        # is fixed per point (by hash), so a spot you've learned stays a spot.
        _n_points = sum(_stop_points(_sf) for _c in cells
                        for _sf in _placed_forts.get(_c, [])
                        if _sf.get("kind") != "gym" and _stop_in_range(_sf))
        _keep = min(1.0, (0.85 * MAX_WILD * 4.0) / max(1, _n_points))
        _stops_here = _n_points > 0
        _all_up = []
        for _c in cells:
            for _sf in _placed_forts.get(_c, []):
                if _sf.get("kind") == "gym" or not _stop_in_range(_sf):
                    continue
                for k in range(_stop_points(_sf)):
                    if ((_stable_hash(_sf["id"]) ^ (k * 0x632BE5AB)) % 10000) / 10000.0 >= _keep:
                        continue                          # thinned out in a crowded area
                    _ploc = _random.Random((_stable_hash(_sf["id"]) ^ (k * 0x2545F491)
                                            ^ 0x570F5) & 0x7FFFFFFF)
                    _ploc.uniform(-0.4, 0.4)
                    _ploc.random()
                    _off = int(_ploc.random() * 3_600_000)
                    _since = (now - _off) % 3_600_000
                    if _since < 15 * 60_000:
                        _all_up.append((now - _since, _stable_hash(_sf["id"]) ^ k,
                                        _sf["id"], k))
        _all_up.sort()
        _stop_pick = {(sid, k) for _t, _h, sid, k in _all_up[:MAX_WILD]}

    spawned = forts_n = wild_n = 0
    _l17_n = 0
    for cid in cells:
        catch, forts, wild, spawns, nearby = [], [], [], [], []
        ctr = _cell_center(cid)
        # ~N wild Pokemon in the general area of each real stop in this cell, so the map
        # is alive wherever there are stops -- not only around the trainer. Runs BEFORE
        # the random field so stops get first claim on the per-refresh budget; the hard
        # MAX_WILD cap still applies (a dense city fills up across the nearest stops).
        if _proc_spawns and _ps_base:
            for _sf in _placed_forts.get(cid, []):
                if wild_n >= MAX_WILD and _stop_pick is None:
                    break
                if _sf.get("kind") == "gym" or not _stop_in_range(_sf):
                    continue
                _sla, _sln = _sf["lat"], _sf["lng"]
                _park = bool(_sf.get("park"))
                _per_stop = _stop_points(_sf)
                _stimed = (_cfg.get("spawns", "realistic_2016", cast=bool)
                           and _cfg.get("spawns", "hourly_spawn_points", cast=bool))
                # Gather every spawn that's up around this stop first, then show the
                # ones that appeared EARLIEST. With the map capped, taking them in a
                # fixed order made spawns blink in and out as others came and went;
                # oldest-first means a Pokemon on screen keeps its place until it
                # despawns, and newcomers only fill slots that free up.
                _cands = []
                for k in range(_per_stop):
                    _ploc = _random.Random((_stable_hash(_sf["id"]) ^ (k * 0x2545F491)
                                            ^ 0x570F5) & 0x7FFFFFFF)
                    ang = 2 * _math.pi * k / _per_stop + _ploc.uniform(-0.4, 0.4)
                    # 15-60m: the stop's general area; a park's spawns spread
                    # out over the park instead (15-120m)
                    dist = 15.0 + _ploc.random() * (105.0 if _park else 45.0)
                    dl = _sla + (dist * _math.cos(ang)) / 111320.0
                    dn = _sln + (dist * _math.sin(ang)) / (
                        111320.0 * max(0.2, _math.cos(_math.radians(_sla))))
                    if _stimed:
                        _off = int(_ploc.random() * 3_600_000)       # its minute of the hour
                        _since = (now - _off) % 3_600_000
                        if _since >= 15 * 60_000:
                            continue                                  # not up right now
                        _slot = (now - _off) // 3_600_000
                        _p_expire = now - _since + 15 * 60_000
                    else:
                        _slot, _p_expire = _win, expire
                    _cands.append((_p_expire, k, dl, dn, _slot))
                _cands.sort()
                for _p_expire, k, dl, dn, _slot in _cands:
                    if wild_n >= MAX_WILD and _stop_pick is None:
                        break                           # (picked ones already fit the cap)
                    if _stop_pick is not None and (_sf["id"], k) not in _stop_pick:
                        continue                         # didn't make this refresh's cut
                    r = _random.Random((_stable_hash(_sf["id"]) ^ (_slot * 0x9E3779B1)
                                        ^ (k * 0x2545F491) ^ 0x570F5) & 0x7FFFFFFF)
                    eid = (_stable_hash(_sf["id"]) ^ (k * 0x9E3779B1) ^ (_slot * 0x85EBCA6B)
                           ^ 0x570F5) & ((1 << 62) - 1)
                    if _world.is_despawned(eid):
                        continue
                    pid = _pick_species(r, _ev, dl, dn,
                                        park=(_sla, _sln) if _park else False)
                    cp = _pick_cp(r, _ev, pid)
                    sid = _hex_id((_sf["id"], "s", k), 11)
                    wild.append(build_wild_pokemon(eid, dl, dn, sid, pid, now,
                                                   max(1000, _p_expire - now), cp=cp))
                    catch.append(build_map_pokemon(sid, eid, pid, dl, dn, _p_expire))
                    _world.remember_spawn(eid, pid, dl, dn, cp, sid, _p_expire)
                    spawns.append(build_spawn_point(dl, dn))
                    _sight(nearby, pid, dl, dn, eid)
                    wild_n += 1
        if ctr and _proc_spawns and wild_n < MAX_WILD:
            # Wild Pokemon in EVERY level-17 child of this cell (16 of them), rather
            # than one at the level-15 centre. Seeded per (l17 cell, index, window)
            # so the map is stable for the whole window and re-rolls with it.
            _kids = _l17_centres(cid)
            # 2016 spawn timing (spawns.hourly_spawn_points): every spawn point has its
            # own fixed minute of the hour, appears then, and stays for 15 minutes --
            # instead of the whole map re-rolling together. Only ~1 in 4 points is up
            # at any moment, so walk up to 4x as many points to keep the map as busy.
            _timed = (_cfg.get("spawns", "realistic_2016", cast=bool)
                      and _cfg.get("spawns", "hourly_spawn_points", cast=bool))
            _want = _budget.get(cid, 0)
            # With 2016 timing, stops carry the map wherever there are any (their
            # spawns are picked globally, oldest first); this random field only fills
            # stop-less areas, so the two never fight over the cap.
            if _timed and _stops_here:
                _want = 0
            _got = 0
            _field = []
            for k in range(_want * 4 if _timed else _want):
                if not _kids:
                    break
                # Spread them over the level-15 cell by walking its level-17
                # children in turn, then jittering inside whichever one we land on.
                _kid, _clat, _clng = _kids[k % len(_kids)]
                # The spawn point's LOCATION is seeded WITHOUT the window, so the
                # spot stays put and only the species/CP rotate -- real 2016 spawn
                # points you can learn. (Scatter inside the ~75m level-17 cell.)
                loc = _random.Random((_kid ^ (k * 0x2545F4914F6CDD1D))
                                     & ((1 << 63) - 1))
                jl = _clat + (loc.random() - 0.5) * 0.00060
                jn = _clng + (loc.random() - 0.5) * 0.00060
                if _timed:
                    _off = int(loc.random() * 3_600_000)          # this point's minute
                    _since = (now - _off) % 3_600_000             # since it last appeared
                    if _since >= 15 * 60_000:
                        continue                                   # not up right now
                    _appear = (now - _off) // 3_600_000            # which appearance
                    seed = (_kid ^ (_appear * 0x9E3779B97F4A7C15)
                            ^ (k * 0x2545F4914F6CDD1D)) & ((1 << 63) - 1)
                    _p_expire = now - _since + 15 * 60_000
                else:
                    seed = (_kid ^ (_win * 0x9E3779B97F4A7C15)
                            ^ (k * 0x2545F4914F6CDD1D)) & ((1 << 63) - 1)
                    _p_expire = expire
                _field.append((_p_expire, k, _kid, _clat, _clng, jl, jn, seed))
            _field.sort()                  # oldest first: nothing on screen gets bumped
            for _p_expire, k, _kid, _clat, _clng, jl, jn, seed in _field:
                if wild_n >= MAX_WILD or _got >= _want:
                    break
                rnd = _random.Random(seed)
                pid = _pick_species(rnd, _ev, _clat, _clng)
                eid = (seed ^ 0x5BD1E995ABCD) & ((1 << 63) - 1)
                sid = _hex_id((_kid, k), 11)
                _cp = _pick_cp(rnd, _ev, pid)
                # skip it if it was already caught during this appearance, otherwise
                # the next map refresh hands the same Pokemon straight back
                if _world.is_despawned(eid):
                    continue
                _left = max(1000, _p_expire - now)
                wild.append(build_wild_pokemon(eid, jl, jn, sid, pid, now,
                                               _left, cp=_cp))
                catch.append(build_map_pokemon(sid, eid, pid, jl, jn, _p_expire))
                _world.remember_spawn(eid, pid, jl, jn, _cp, sid, _p_expire)
                spawns.append(build_spawn_point(jl, jn))
                _sight(nearby, pid, jl, jn, eid)
                wild_n += 1
                _got += 1
                _l17_n += 1
        if cid == player_cell and _proc_spawns:
            # a cluster of wild Pokemon right around the trainer (spread within ~65m)
            # so there are always plenty in view no matter which way you look
            for k in range(_near_n):
                r = _random.Random(cid ^ (_win * 0x9E3779B97F4A7C15)
                                    ^ (k * 0x2545F4914F6CDD1D))
                pid2 = _pick_species(r, _ev, lat, lng)
                # Spread them around the trainer instead of stacking them on the
                # same spot: each one gets its own angular slice, at 25-65m. That
                # keeps them inside MapSettings.pokemon_visible_range (~70m) while
                # leaving real walking distance between them.
                ang = (2 * _math.pi * k / max(1, _near_n)) + r.uniform(-0.35, 0.35)
                _d0 = _cfg.get("spawns", "nearest_distance_m", cast=float)
                _d1 = _cfg.get("spawns", "farthest_distance_m", cast=float)
                dist = _d0 + r.random() * max(1.0, _d1 - _d0)     # metres
                dlat = lat + (dist * _math.cos(ang)) / 111320.0
                dlng = lng + (dist * _math.sin(ang)) / (
                    111320.0 * max(0.2, _math.cos(_math.radians(lat))))
                eid2 = (cid ^ (0x1234ABCD5678 + k * 0x9E3779B1)
                        ^ (_win * 0x85EBCA6B)) & ((1 << 63) - 1)
                sid2 = _hex_id((cid, k), 11)
                _cp2 = _pick_cp(r, _ev, pid2)
                if _world.is_despawned(eid2):   # already caught in this window
                    continue
                wild.append(build_wild_pokemon(eid2, dlat, dlng, sid2, pid2, now,
                                               SPAWN_MS, cp=_cp2))
                catch.append(build_map_pokemon(sid2, eid2, pid2, dlat, dlng, expire))
                _world.remember_spawn(eid2, pid2, dlat, dlng, _cp2, sid2, expire)
                spawns.append(build_spawn_point(dlat, dlng))
                _sight(nearby, pid2, dlat, dlng, eid2)
        if _proc_forts and forts_n < MAX_FORTS:
            forts = l17_forts(cid, now)[:max(0, MAX_FORTS - forts_n)]
            forts_n += len(forts)
        if (cid == player_cell and _proc_forts
                and _cfg.get("pokestops", "anchor_near_player", cast=bool)):
            # OFF by default. These were placed RELATIVE to the trainer so a
            # stationary player always had a spinnable stop within the ~40m radius --
            # but that means a fresh trio (2 stops + a gym) is dropped at your feet on
            # every move, so DRIVING spammed stops/gyms all down the road. With this
            # off, forts come only from the fixed geographic cell centres (l17_forts)
            # + hand-placed ones, which stay put as you pass them.
            near = [(0.00020, -0.00010, False),    # PokeStop ~24m NW
                    (-0.00012, 0.00016, False),    # PokeStop ~22m SE
                    (0.00025, 0.00028, True)]      # Gym ~40m NE
            for j, (dla, dln, is_gym) in enumerate(near):
                fid = f"{_hex_id((cid, 'near', j))}.{16 if is_gym else 11}"
                forts = list(forts) + [build_fort(fid, lat + dla, lng + dln,
                                                  now, is_gym=is_gym)]
            forts_n += len(near)
        # --- hand-placed objects from the World Manager -------------------
        for _f in _placed_forts.get(cid, []):
            _gym = _f.get("kind") == "gym"
            forts = list(forts) + [build_fort(
                f"{_hex_id(_f['id'])}.{16 if _gym else 11}",
                _f["lat"], _f["lng"], now, is_gym=_gym)]
            _fid = f"{_hex_id(_f['id'])}.{16 if _gym else 11}"
            _PLACED_NAMES[_fid] = _f.get("name", "")
            if _f.get("image"):
                _PLACED_IMAGES[_fid] = _f["image"]
            forts_n += 1
        for _s in _placed_spawns.get(cid, []):
            _pid = int(_s.get("pokemon_id", 0) or 0)
            if _pid == 0:                      # "random spawn point"
                _pid = _pick_species(_random.Random(now // 600000 ^ hash(_s["id"])),
                                     _ev, _s["lat"], _s["lng"])
            _eid = (hash(_s["id"]) ^ 0x50AC3D) & ((1 << 62) - 1)
            _sid = _hex_id(_s["id"], 11)
            _pcp = 200 + (_eid % 800)
            _pcap = int(_max_reachable_cp(_pid))
            if _pcap > 0:
                _pcp = min(_pcp, _pcap)
            wild.append(build_wild_pokemon(_eid, _s["lat"], _s["lng"], _sid, _pid,
                                           now, SPAWN_MS, cp=_pcp))
            catch.append(build_map_pokemon(_sid, _eid, _pid, _s["lat"], _s["lng"], expire))
            _world.remember_spawn(_eid, _pid, _s["lat"], _s["lng"], _pcp, _sid, expire)
            spawns.append(build_spawn_point(_s["lat"], _s["lng"]))
            _sight(nearby, _pid, _s["lat"], _s["lng"], _eid)

        # Incense: its Pokemon (see _incense_spawns) all ride on the trainer's own cell
        # pass, whichever cell they stand in -- the client may not have asked for that
        # one this refresh, and it draws a Pokemon by its lat/lng anyway. Not gated on
        # procedural_spawns: an Incense you burn must bring something even on a
        # hand-placed-only map.
        if cid == player_cell:
            for _s in _incense_spawns(lat, lng, now):
                wild.append(build_wild_pokemon(_s["eid"], _s["lat"], _s["lng"], _s["sid"],
                                               _s["pid"], now, _s["gone"] - now, cp=_s["cp"]))
                catch.append(build_map_pokemon(_s["sid"], _s["eid"], _s["pid"],
                                               _s["lat"], _s["lng"], _s["gone"]))
                spawns.append(build_spawn_point(_s["lat"], _s["lng"]))
                _sight(nearby, _s["pid"], _s["lat"], _s["lng"], _s["eid"])

        # Lures: extra Pokemon clustered on any lured stop in this cell. (Not gated on
        # procedural_spawns, like the Incense above.)
        # The client often asks for a single cell, and not the stop's: then they ride
        # on the trainer's cell (within 500 m), like the Incense ones. Before this a
        # Lure placed standing next to the stop brought nothing until its cell happened
        # to be asked for again.
        for _lf, _lm in _lured.items():
            _pos = (_fort_pos.get(_lf) or _FORT_LATLNG.get(_lf)
                    or ((_lm["lat"], _lm["lng"]) if "lat" in _lm and "lng" in _lm else None))
            if not _pos:
                continue
            _lc = _cell_of(_pos[0], _pos[1])
            if _lc != cid and not (
                    cid == player_cell and _lc not in cells
                    and _math.hypot((_pos[0] - lat) * 111320.0,
                                    (_pos[1] - lng) * 111320.0
                                    * max(0.2, _math.cos(_math.radians(lat)))) < 500.0):
                continue
            _n = _cfg.get("boosts", "lure_extra_spawns", cast=int)
            for k in range(_n):
                r = _random.Random((_stable_hash(_lf) ^ (_win * 0x9E3779B1)
                                    ^ (k * 0x2545F491)) & 0x7FFFFFFF)
                ang = 2 * _math.pi * k / max(1, _n) + r.uniform(-0.4, 0.4)
                dist = 8.0 + r.random() * 22.0
                dl = _pos[0] + (dist * _math.cos(ang)) / 111320.0
                dn = _pos[1] + (dist * _math.sin(ang)) / (
                    111320.0 * max(0.2, _math.cos(_math.radians(_pos[0]))))
                eid = (_stable_hash(_lf) ^ 0x1D4E ^ (k * 0x9E3779B1)
                       ^ (_win * 0x85EBCA6B)) & ((1 << 62) - 1)
                if _world.is_despawned(eid):
                    continue
                pid = _pick_species(r, _ev, _pos[0], _pos[1])
                cp = _pick_cp(r, _ev, pid)
                sid = _hex_id((eid, "lure"), 11)
                wild.append(build_wild_pokemon(eid, dl, dn, sid, pid, now, SPAWN_MS, cp=cp))
                catch.append(build_map_pokemon(sid, eid, pid, dl, dn, expire))
                _world.remember_spawn(eid, pid, dl, dn, cp, sid, expire)
                spawns.append(build_spawn_point(dl, dn))
                _sight(nearby, pid, dl, dn, eid)

        # A defeated raid boss waiting at the trainer's feet (their cell only).
        if cid == player_cell:
            for _b in _world.bonus_spawns(_world.current().username):
                if _world.is_despawned(_b["eid"]):
                    continue
                _bsid = _hex_id((_b["eid"], "raid"), 11)
                wild.append(build_wild_pokemon(_b["eid"], _b["lat"], _b["lng"],
                                               _bsid, _b["pid"], now,
                                               max(60_000, _b["expires_ms"] - now),
                                               cp=_b["cp"]))
                catch.append(build_map_pokemon(_bsid, _b["eid"], _b["pid"],
                                               _b["lat"], _b["lng"], _b["expires_ms"]))
                _world.remember_spawn(_b["eid"], _b["pid"], _b["lat"], _b["lng"],
                                      _b["cp"], _bsid, _b["expires_ms"])
                spawns.append(build_spawn_point(_b["lat"], _b["lng"]))
                _sight(nearby, _b["pid"], _b["lat"], _b["lng"], _b["eid"])

        spawned += len(wild)
        w.message(1, build_map_cell(cid, now, catch, forts, wild,
                                    spawn_points=spawns, nearby=nearby))
    w.uint(2, 1).uint(3, 1)   # status=SUCCESS, time_of_day=DAY
    # NOTE: POGOServer (0.35) omits time_of_day, but the 0.29 client defaults to
    # NIGHT without it -- the encounter screen renders black. Keep sending DAY.
    tag = "real fix -> spawns at player" if have_fix else "NO-GPS-FIX (0,0)"
    print(f"   [map] {len(cell_ids)} req cells, {len(cells)} sent; "
          f"player ({lat:.5f},{lng:.5f}) [{tag}]; "
          f"{spawned} mons, {forts_n} stops/gyms", flush=True)
    return w.to_bytes()


_GAME_MASTER = None

def build_download_item_templates_response(templates=None) -> bytes:
    # SERVE_GAME_MASTER=1 -> serve the full 2016 game master (game_master.bin). The
    # client loads+applies it but then boot-loops on the asset layer (wants the real
    # CDN asset bundles we don't host). Default OFF -> minimal templates so the client
    # finishes loading and reaches the playable MAP (trainer at your location).
    global _GAME_MASTER
    if os.environ.get("SERVE_GAME_MASTER") == "1":
        if _GAME_MASTER is None:
            path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "game_master.bin")
            try:
                with open(path, "rb") as fh:
                    raw = fh.read()
                # STRIP the master's OWN timestamp (field 3) and keep only result +
                # templates, so the TEMPLATES_TS we append below is the ONLY version
                # the client sees. The authentic 2016 master carries its own ts
                # (1471916269862) which != TEMPLATES_TS; leaving both in means a client
                # that reads the first field-3 sees a version different from what
                # DOWNLOAD_REMOTE_CONFIG_VERSION advertised -> it rejects the master and
                # rendering (incl. the tutorial starter) glitches. Rebuilding drops the
                # stray timestamp. (The old CONVERTED master happened to bake the same
                # ts as TEMPLATES_TS, so the duplicate was harmless -- hence this only
                # broke after swapping in the authentic file.)
                d = pb.decode(raw)
                w = pb.Writer()
                res = pb.get(d, 1, pb.WT_VARINT)
                if res is not None:
                    w.uint(1, res)
                for t in pb.get_all(d, 2):
                    w.message(2, t)
                for t in build_custom_badge_templates():  # our medals' targets
                    w.message(2, t)
                for t in build_shiny_item_templates():    # Shiny Incense's Item (402)
                    w.message(2, t)
                for t in build_gen2_templates(d):         # Gen 2 test species (#152)
                    w.message(2, t)
                _GAME_MASTER = w.to_bytes()
            except OSError:
                _GAME_MASTER = b""
        if _GAME_MASTER:
            # Append the single authoritative version. Bump TEMPLATES_TS to force a
            # re-download without regenerating the .bin.
            return _GAME_MASTER + pb.Writer().uint(3, TEMPLATES_TS).to_bytes()
    w = pb.Writer().uint(1, 1)                          # success
    for t in (templates or [build_item_template("PRIVATE_SERVER_0001")]):
        w.message(2, t)
    return w.uint(3, TEMPLATES_TS).to_bytes()


def build_download_remote_config_version_response(platform="android") -> bytes:
    # DownloadRemoteConfigVersionResponse { result=1 SUCCESS,
    #   item_templates_timestamp_ms=2, asset_digest_timestamp_ms=3 }
    # asset_digest_timestamp_ms MUST equal the digest file's own timestamp (a
    # microsecond value, e.g. 1467338276561000) -- not a millisecond clock and not an
    # invented constant. If it doesn't match, the client never treats the digest as
    # current and keeps re-fetching it instead of using the bundles.
    return (pb.Writer()
            .uint(1, 1)                 # result = SUCCESS
            .uint(2, TEMPLATES_TS)      # item templates: ordinary ms
            .uint(3, digest_timestamp(platform) or ASSET_TS)
            .to_bytes())


def build_download_settings_response() -> bytes:
    # DownloadSettingsResponse { error=1, hash=2, settings=3 GlobalSettings }
    # GlobalSettings { fort_settings=2, map_settings=3, level_settings=4,
    #                  inventory_settings=5, minimum_client_version=6 }
    #
    # These field numbers were previously GUESSED and were WRONG: map_settings was
    # written into slot 2 (fort_settings) and a bare string into slot 5
    # (inventory_settings). Consequences, both observed live:
    #   * FortSettings.interaction_range_meters never arrived -> defaulted to 0
    #     -> PokeStops render but CANNOT BE SPUN at any distance.
    #   * MapSettings.pokemon_visible_range never arrived -> defaulted to 0
    #     -> wild Pokemon are never drawn.
    # Values below are the genuine 2016 ones taken from maierfelix/POGOServer.
    # Reach is configurable (settings.distances); the defaults are the genuine
    # 2016 numbers. The client enforces all of this -- we never check position --
    # so these values ARE the reach.
    _reach = _cfg.get("distances", "fort_interaction_m", cast=float)
    _enc = _cfg.get("distances", "encounter_m", cast=float)
    _vis = _cfg.get("distances", "pokemon_visible_m", cast=float)
    fort_settings = (pb.Writer()
                     .double(1, _reach)                 # interaction_range_meters
                     .int_(2, 10)                       # max_total_deployed_pokemon
                     .int_(3, 1)                        # max_player_deployed_pokemon
                     .double(4, 8.062745098039215)      # deploy_stamina_multiplier
                     .double(5, 0.0)                    # deploy_attack_multiplier
                     .double(6, max(1000.0156862745098, _reach))
                     .to_bytes())                       # far_interaction_range_meters
    map_settings = (pb.Writer()
                    .double(1, _vis)                    # pokemon_visible_range
                    .double(2, 751.0156862745098)       # poke_nav_range_meters
                    .double(3, _enc)                    # encounter_range_meters
                    .float_(4, 10.007843017578125)      # get_map_objects_min_refresh_seconds
                    .float_(5, 11.01568603515625)       # get_map_objects_max_refresh_seconds
                    .float_(6, 10.007843017578125)      # get_map_objects_min_distance_meters
                    .string(7, _cfg.get("map", "google_maps_api_key",
                                        env="GOOGLE_MAPS_API_KEY", cast=str) or "")
                    .to_bytes())
    inventory_settings = (pb.Writer()
                          .int_(1, 1000)                # max_pokemon
                          .int_(2, 1000)                # max_bag_items
                          .int_(3, 250)                 # base_pokemon
                          .int_(4, 350)                 # base_bag_items
                          .int_(5, 9)                   # base_eggs
                          .to_bytes())
    # LevelSettingsProto { trainer_cp_modifier=2, trainer_difficulty_modifier=3 }
    # (tags read from the 0.29 metadata). Values are the ones seen in 2016
    # captures. Wire type is double per POGOProtos; if the client disagrees it
    # skips the unknown tag rather than failing, so a mismatch is harmless.
    level_settings = (pb.Writer()
                      .double(2, 2.0)                   # trainer_cp_modifier
                      .double(3, 0.2)                   # trainer_difficulty_modifier
                      .to_bytes())
    # This is every field the 0.29 GlobalSettingsProto has (checked with
    # tools/metadata_fields.py) -- nothing the client reads is left unset.
    settings = (pb.Writer()
                .message(2, fort_settings)
                .message(3, map_settings)
                .message(4, level_settings)
                .message(5, inventory_settings)
                # minimum_client_version. Always 0.29.0, which admits both the
                # 0.29 and 0.35 clients. It used to be a World Manager toggle,
                # removed because the client ignores this field entirely (0.35.0
                # was set here for weeks and the 0.29 iPhone kept logging in).
                .string(6, "0.29.0")
                .to_bytes())
    # The client caches GlobalSettings against this hash and will NOT re-read
    # them while it stays the same -- which is how a settings change silently
    # does nothing. Derive it from the bytes so any edit invalidates the cache
    # by itself, instead of relying on someone remembering to bump a constant.
    _hash = SETTINGS_HASH + "-" + _hashlib.md5(settings).hexdigest()[:8]
    return (pb.Writer()
            .string(2, _hash)           # hash
            .message(3, settings)       # settings
            .to_bytes())


def _auth_ticket_mac(start: bytes, expire_ms: int) -> bytes:
    import auth
    return auth.mac(b"ticket\x00" + start + struct.pack(">Q", expire_ms))


def build_auth_ticket(username: str = "", ttl_seconds: int = 2 * 60 * 60) -> bytes:
    """AuthTicket naming `username`. `end` is this server's signature over the
    rest, so a ticket somebody made up (or edited) is not accepted back."""
    start = _AT_MAGIC + username.encode("utf-8") + b"\x00" + os.urandom(16)
    expire = int(time.time() * 1000) + ttl_seconds * 1000
    return (pb.Writer()
            .bytes_(AT_START, start)
            .uint(AT_EXPIRE, expire)
            .bytes_(AT_END, _auth_ticket_mac(start, expire))
            .to_bytes())


def username_from_auth_ticket(ticket_bytes: bytes):
    """The trainer an AuthTicket was issued to -- None unless we signed it and
    it has not expired."""
    try:
        t = pb.decode(ticket_bytes)
        start = pb.get(t, AT_START, pb.WT_LEN)
        expire = pb.get(t, AT_EXPIRE, pb.WT_VARINT) or 0
        end = pb.get(t, AT_END, pb.WT_LEN)
        if not (isinstance(start, bytes) and isinstance(end, bytes)
                and start.startswith(_AT_MAGIC)):
            return None
        if expire < time.time() * 1000:
            return None
        if not hmac.compare_digest(end, _auth_ticket_mac(start, expire)):
            return None
        return start[len(_AT_MAGIC):].split(b"\x00", 1)[0].decode("utf-8") or None
    except Exception:
        pass
    return None


def auth_token_from_envelope(fields):
    """Pull the PTC/Google token string out of RequestEnvelope.auth_info."""
    auth_info = pb.get(fields, RE_AUTH_INFO, pb.WT_LEN)
    if not isinstance(auth_info, bytes):
        return None
    ai = pb.decode(auth_info)
    token_msg = pb.get(ai, AI_TOKEN, pb.WT_LEN)
    if isinstance(token_msg, bytes):
        contents = pb.get(pb.decode(token_msg), AI_TOKEN_CONTENTS, pb.WT_LEN)
        if isinstance(contents, bytes):
            return contents.decode("utf-8", "replace")
    return None


def build_response_envelope(*, status_code, request_id, returns=(),
                            api_url=None, auth_ticket=None, error=None,
                            unknown6=None) -> bytes:
    w = pb.Writer().uint(RESP_STATUS_CODE, status_code)
    if request_id is not None:
        w.uint(RESP_REQUEST_ID, request_id)
    if api_url:
        w.string(RESP_API_URL, api_url)
    if error:
        w.string(RESP_ERROR, error)
    if unknown6 is not None:                 # platform response(s): the shop screen
        for u in (unknown6 if isinstance(unknown6, (list, tuple)) else [unknown6]):
            w.bytes_(RESP_UNKNOWN6, u)
    if auth_ticket is not None:
        w.message(RESP_AUTH_TICKET, auth_ticket)
    for r in returns:
        w.bytes_(RESP_RETURNS, r)
    return w.to_bytes()


def resolve_username(fields):
    """The signed-in trainer: from the auth_info token, else the auth_ticket.
    None when neither is one this server signed -- the caller must refuse."""
    import auth
    token = auth_token_from_envelope(fields)
    if token:
        u = auth.verify(token, "a")
        if u:
            return u
    ticket = pb.get(fields, RE_AUTH_TICKET, pb.WT_LEN)
    if isinstance(ticket, bytes):
        u = username_from_auth_ticket(ticket)
        if u:
            return u
    return None


def parse_request_envelope(buf: bytes):
    """Return (request_id, [(request_type, request_message_bytes), ...], fields)."""
    fields = pb.decode(buf)
    request_id = pb.get(fields, RE_REQUEST_ID, pb.WT_VARINT)
    reqs = []
    for raw in pb.get_all(fields, RE_REQUESTS):
        if isinstance(raw, bytes):
            inner = pb.decode(raw)
            rtype = pb.get(inner, REQ_TYPE, pb.WT_VARINT) or 0
            rmsg = pb.get(inner, REQ_MESSAGE, pb.WT_LEN) or b""
            reqs.append((rtype, rmsg))
    return request_id, reqs, fields


def wants_shop(fields):
    """True if this envelope is the client's Shop-screen poll: it carries a
    platform request of type 5 ("list IAP items"). The client sends this (with an
    empty requests list) whenever the in-game Shop is open, and expects the item
    list back in the response's field-6 platform response."""
    for raw in pb.get_all(fields, RE_UNKNOWN6):
        if isinstance(raw, bytes):
            try:
                if pb.get(pb.decode(raw), 1, pb.WT_VARINT) == PLAT_SHOP:
                    return True
            except Exception:
                pass
    return False


def buy_item_id(fields):
    """If this envelope is a shop PURCHASE (platform request type 2), return the
    item_id string being bought (e.g. 'pgorelease.pokeball.20'); else None."""
    for raw in pb.get_all(fields, RE_UNKNOWN6):
        if isinstance(raw, bytes):
            try:
                d = pb.decode(raw)
                if pb.get(d, 1, pb.WT_VARINT) == PLAT_BUY:
                    payload = pb.get(d, 2, pb.WT_LEN)
                    if isinstance(payload, bytes):
                        item = pb.get(pb.decode(payload), 1, pb.WT_LEN)
                        if isinstance(item, bytes):
                            return item.decode("utf-8", "replace")
            except Exception:
                pass
    return None


# ---------------------------------------------- the rest of the 0.29 Method enum
# Everything below answers a request the 2016 UI rarely or never sends. Field
# numbers are read from the 0.29 client's own metadata (tools/metadata_fields.py
# <Name>Proto <Name>OutProto). Result enums follow Niantic's usual 0=UNSET,
# 1=SUCCESS; the failure codes are NOT verified against the client.

def _str_field(f, n):
    v = pb.get(f, n, pb.WT_LEN)
    return v.decode("utf-8", "replace") if isinstance(v, bytes) else ""


def parse_fort_recall(msg):
    """FortRecallProto { fort_id=1, pokemon_id=2 fixed64, lat=3, lng=4 }."""
    f = pb.decode(msg)
    return (_str_field(f, 1), pb.get(f, 2, pb.WT_64) or 0,
            _f64_to_double(pb.get(f, 3, pb.WT_64)),
            _f64_to_double(pb.get(f, 4, pb.WT_64)))


def build_fort_recall_response(fort_id, uid, lat, lng) -> bytes:
    """FortRecallOutProto { result=1, fort_details_out_proto=2 }. Takes your
    defender back off the gym (world.recall already exists for gym logic)."""
    import world
    if not world.recall(fort_id, uid):
        return pb.Writer().uint(1, 3).to_bytes()          # ERROR_POKEMON_NOT_ON_FORT
    return (pb.Writer().uint(1, 1)
            .message(2, build_fort_details_response(fort_id, lat, lng))
            .to_bytes())


def parse_use_item_gym(msg):
    """UseItemGymProto { item=1, gym_id=2, lat=3, lng=4 }."""
    f = pb.decode(msg)
    return pb.get(f, 1, pb.WT_VARINT) or 0, _str_field(f, 2)


def build_use_item_gym_response(gym_id) -> bytes:
    """UseItemGymOutProto { result=1, updated_gp=2 } -- gp = the gym's prestige.
    No gym item exists in 2016, so nothing is spent; we report the gym as is."""
    import world
    return (pb.Writer().uint(1, 1)
            .int_(2, int(world.gym_prestige(gym_id) or 0)).to_bytes())


def build_collect_daily_bonus_response() -> bytes:
    """CollectDailyBonusOutProto { result=1 }. The 2016 daily bonus is the
    defender shield (#146, handled separately); this generic one has no payout
    defined anywhere in the client, so it just succeeds."""
    return pb.Writer().uint(1, 1).to_bytes()


def parse_special_encounter(msg):
    """IncenseEncounterProto { encounter_id=1, encounter_location=2 } and
    DiskEncounterProto { encounter_id=1, fort_id=2, ... } -- both start with a
    fixed64 encounter id."""
    f = pb.decode(msg)
    return pb.get(f, 1, pb.WT_64) or pb.get(f, 1, pb.WT_VARINT) or 0


def build_special_encounter_response(encounter_id) -> bytes:
    """IncenseEncounterOutProto / DiskEncounterOutProto { result=1, pokemon=2
    PokemonProto, capture_probability=3 }. Incense and lure Pokemon are all in
    the spawn table (world.remember_spawn), so the same lookup answers both. After this the client
    uses the normal CATCH_POKEMON, which already works off world.SPAWNS."""
    import world
    s = world.get_spawn(encounter_id)
    if not s:
        return pb.Writer().uint(1, 2).to_bytes()          # gone (unverified code)
    world.bump("pokemons_encountered")
    world.pokedex_saw(s["pokemon_id"])
    return (pb.Writer().uint(1, 1)
            .message(2, build_pokemon_data(s["pokemon_id"], wild_uid(encounter_id), s["cp"]))
            .message(3, build_capture_probability(s["pokemon_id"], s["cp"]))
            .to_bytes())


def build_equip_badge_response(msg) -> bytes:
    """EquipBadgeProto { badge=1 } -> EquipBadgeOutProto { result=1, equipped=2
    EquippedBadgeProto { equipped_badge=1, level=2, next_change_ms=3 } }."""
    badge = pb.get(pb.decode(msg), 1, pb.WT_VARINT) or 0
    rank = next((r for bt, r, *_ in badge_progress() if bt == badge), 0)
    eq = pb.Writer().uint(1, badge).int_(2, rank).int_(3, 0).to_bytes()
    return pb.Writer().uint(1, 1).message(2, eq).to_bytes()


def build_echo_response() -> bytes:
    """EchoOutProto { context=1 } -- a ping."""
    return pb.Writer().string(1, "bracky").to_bytes()


def build_debug_update_inventory_response(msg) -> bytes:
    """DebugUpdateInventoryProto { pokemon=1, item=2 (ItemProto {item_id=1,
    count=2}) } -> { success=1 }. Grants the listed items; Pokemon are ignored."""
    import world
    for raw in pb.get_all(pb.decode(msg), 2):
        if isinstance(raw, bytes):
            it = pb.decode(raw)
            iid, n = pb.get(it, 1, pb.WT_VARINT) or 0, pb.get(it, 2, pb.WT_VARINT) or 0
            if iid and n > 0:
                world.add_item(iid, n)
    return pb.Writer().bool_(1, True).to_bytes()


def build_debug_delete_player_response() -> bytes:
    """DebugDeletePlayerOutProto { success=1 }. Deliberately REFUSED: a stray
    debug call must never wipe a save."""
    return pb.Writer().bool_(1, False).to_bytes()


def parse_player_update(msg):
    """PlayerUpdateProto { lat=1 double, lng=2 double }."""
    f = pb.decode(msg)
    return (_f64_to_double(pb.get(f, 1, pb.WT_64)),
            _f64_to_double(pb.get(f, 2, pb.WT_64)))


# ------------------------------------------------------------------ the Journal
def build_action_log_response() -> bytes:
    """The in-game Journal (request #801, SFIDA_ACTION_LOG in POGOProtos). Field
    numbers read from the 0.29 client's own metadata:
      GetActionLogResponse { result=1, log=2 repeated ActionLogEntry }
      ActionLogEntry { timestamp_ms=1, sfida=2 bool, catch_pokemon=3, fort_search=4 }
      CatchPokemonLogEntry { result=1 (1=CAPTURED 2=FLED), pokedex_number=2,
                             combat_points=3, pokemon_id=4 fixed64 }
      FortSearchLogEntry { result=1 (1=SUCCESS), fort_id=2, items=3 repeated
                           ItemProto{item=1, count=2}, eggs=4 }
    The screen used to stay empty because the server never sent entries -- the
    client keeps no log of its own. Sent oldest first: the client lists the
    entries bottom-up, so this puts the newest at the top of the screen."""
    import world
    w = pb.Writer().uint(1, 1)                                  # SUCCESS
    for e in world.action_log():
        entry = pb.Writer().int_(1, int(e.get("t", 0)))
        if e.get("kind") == "catch":
            c = (pb.Writer().uint(1, int(e.get("result", 1)))
                 .uint(2, int(e.get("pokemon_id", 0)))
                 .int_(3, int(e.get("cp", 0))))
            if e.get("uid"):
                c.fixed64(4, int(e["uid"]))
            entry.message(3, c.to_bytes())
        elif e.get("kind") == "fort":
            f = pb.Writer().uint(1, 1).string(2, str(e.get("fort_id", "")))
            for iid, cnt in e.get("items") or []:
                f.message(3, pb.Writer().uint(1, int(iid)).int_(2, int(cnt)).to_bytes())
            if e.get("eggs"):
                f.int_(4, int(e["eggs"]))
            entry.message(4, f.to_bytes())
        else:
            continue
        w.message(2, entry.to_bytes())
    return w.to_bytes()
