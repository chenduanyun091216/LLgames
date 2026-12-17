"""Match damage, defeats, and player deaths."""

from dataclasses import dataclass


def attack_credit(player, character):
    participant = getattr(player, 'combat_id', None)
    if participant is not None:
        return participant, character or 'fisher'
    return None


@dataclass
class Tally:
    defeats: int = 0
    damage: float = 0.0
    deaths: int = 0

    def row(self, key):
        return key, self.defeats, round(self.damage, 4)


class CombatStats:
    def __init__(self):
        self._next_id = 0
        self._players = {}
        self._characters = {}
        self._departed = Tally()

    def join(self, player, slot):
        self._next_id += 1
        player.combat_id = self._next_id
        self._players[player.combat_id] = slot, Tally()

    def leave(self, player):
        entry = self._players.pop(player.combat_id, None)
        if entry:
            _, tally = entry
            self._departed.defeats += tally.defeats
            self._departed.damage += tally.damage
            self._departed.deaths += tally.deaths

    def record_death(self, player):
        _, tally = self._players[player.combat_id]
        tally.deaths += 1

    def record(self, credit, damage=0.0, *, defeated=False):
        if credit is None or (damage <= 0 and not defeated):
            return
        participant, character = credit
        entry = self._players.get(participant)
        player = self._departed if entry is None else entry[1]
        role = self._characters.get(character)
        if role is None:
            role = self._characters[character] = Tally()
        for tally in player, role:
            tally.damage += damage
            tally.defeats += int(defeated)

    def snapshot(self):
        entries = sorted(self._players.values(), key=lambda row: row[0])
        if self._departed.defeats or self._departed.damage or self._departed.deaths:
            entries.append((0, self._departed))
        return {
            'players': [tally.row(slot) for slot, tally in entries],
            'characters': [tally.row(key) for key, tally in self._characters.items()],
            # Older clients still unpack the existing three-value player rows.
            'player_deaths': [(slot, tally.deaths) for slot, tally in entries],
        }
