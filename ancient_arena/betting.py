"""Bet payout calculator matching the Lua flow in the supplied source archive.

Source reference: scripts/vscripts/modules/rounds.lua
The calculator deliberately does not estimate duel win probabilities.
"""
from __future__ import annotations

from dataclasses import dataclass
from math import floor, pow
from typing import Optional


@dataclass(frozen=True)
class BetCalculation:
    initial_pool: float
    manual_pool: float
    free_bets_a: int
    free_bets_b: int
    final_pool: float
    side_total_a: float
    side_total_b: float
    actual_stake: int
    max_allowed_stake: int
    target_side: str
    payout_if_win: int
    net_profit_if_win: int
    loss_if_lose: int
    break_even_probability: Optional[float]
    estimated_probability: Optional[float]
    expected_net: Optional[float]
    expected_roi: Optional[float]
    free_duelist_bonus_if_win_a: int
    free_duelist_bonus_if_win_b: int
    notes: tuple[str, ...]


def calculate_bet(
    *,
    round_number: int,
    active_teams: int,
    current_gold: int,
    other_bets_a: int,
    other_bets_b: int,
    proposed_stake: int,
    target_side: str,
    free_duelists_per_side: int = 1,
    estimated_probability_percent: Optional[float] = None,
    is_last_duel: bool = False,
    is_duelist: bool = False,
) -> BetCalculation:
    """Simulate Rounds:OnPlayerConfirmBet + Rounds:CalculateBets.

    ``other_bets_a`` and ``other_bets_b`` must exclude this user's proposed bet.
    Free bets are added in order: side A players first, then side B players, as in
    the source's ``Teams = {fTeam, sTeam}`` loop.
    """
    if not 1 <= round_number <= 120:
        raise ValueError("Номер раунда должен быть от 1 до 120")
    if not 1 <= active_teams <= 8:
        raise ValueError("Количество активных команд должно быть от 1 до 8")
    if current_gold < 0:
        raise ValueError("Текущее золото не может быть отрицательным")
    if other_bets_a < 0 or other_bets_b < 0:
        raise ValueError("Суммы других ставок не могут быть отрицательными")
    if proposed_stake <= 0:
        raise ValueError("Ставка должна быть больше нуля")
    if target_side not in ("A", "B"):
        raise ValueError("Выбери сторону A или B")
    if not 0 <= free_duelists_per_side <= 8:
        raise ValueError("Количество бесплатных ставок на сторону должно быть от 0 до 8")
    if is_duelist:
        raise ValueError("Участники текущей дуэли не могут делать ставку на эту дуэль")
    if is_last_duel:
        raise ValueError("Для последней дуэли обычный механизм выплаты ставок не применяется")

    max_stake = floor(current_gold / 2)
    actual_stake = min(int(proposed_stake), max_stake)
    if actual_stake <= 0:
        raise ValueError("При текущем запасе золота допустимая ставка равна нулю")

    manual_a = int(other_bets_a) + (actual_stake if target_side == "A" else 0)
    manual_b = int(other_bets_b) + (actual_stake if target_side == "B" else 0)

    # rounds.lua: bet_bonus = (152 + 142 * #AllActiveTeams) * 1.024^(RoundNum - 1)
    initial_pool = (152 + 142 * active_teams) * pow(1.024, round_number - 1)
    pool = initial_pool + manual_a + manual_b

    # rounds.lua: for each active player on each duelist team,
    # Gold = floor(current bet_bonus * 0.05), then add Gold to bet_bonus.
    free_values_a: list[int] = []
    free_values_b: list[int] = []
    for _ in range(free_duelists_per_side):
        value = floor(pool * 0.05)
        free_values_a.append(value)
        pool += value
    for _ in range(free_duelists_per_side):
        value = floor(pool * 0.05)
        free_values_b.append(value)
        pool += value
    free_a = sum(free_values_a)
    free_b = sum(free_values_b)

    final_pool = pool
    side_a = manual_a + free_a
    side_b = manual_b + free_b
    winner_side_total = side_a if target_side == "A" else side_b
    payout = floor(final_pool * actual_stake / winner_side_total) if winner_side_total > 0 else 0
    profit = payout - actual_stake
    break_even = (actual_stake / payout) if payout > 0 else None

    p = None
    ev = None
    ev_roi = None
    if estimated_probability_percent is not None:
        if not 0 <= estimated_probability_percent <= 100:
            raise ValueError("Оценка вероятности должна быть от 0 до 100%")
        p = estimated_probability_percent / 100.0
        ev = p * payout - actual_stake
        ev_roi = ev / actual_stake

    # Source: winning free duelists get +20% of final pool when their own ratio < 0.99.
    # This bonus is only for the duelists' free bet, not for outside bettors.
    free_bonus = floor(final_pool * 0.20)
    bonus_a = sum(free_bonus for value in free_values_a if side_a and (value / side_a) < 0.99)
    bonus_b = sum(free_bonus for value in free_values_b if side_b and (value / side_b) < 0.99)

    notes = [
        "Выплата рассчитана как floor(итоговый пул × ваша ставка / сумма ставок на выбранную сторону).",
        "Ставка ограничена половиной текущего золота; сервер игры также применяет это ограничение.",
        "Бесплатные ставки дуэлянтов добавляются последовательно: сначала сторона A, затем B.",
        "Это расчёт выплаты, а не прогноз победителя. Вероятность для EV задаёт пользователь вручную или переносит из LIVE-модели.",
        "Формула восстановлена по переданному исходному архиву; его соответствие текущей Workshop-сборке Season 4 не подтверждено.",
    ]
    if proposed_stake > max_stake:
        notes.append(f"Введённая ставка уменьшена серверным лимитом с {proposed_stake} до {actual_stake} золота.")
    if free_duelists_per_side == 0:
        notes.append("Количество бесплатных ставок выставлено в 0; проверь, что это соответствует текущим правилам матча.")
    return BetCalculation(
        initial_pool=initial_pool,
        manual_pool=manual_a + manual_b,
        free_bets_a=free_a,
        free_bets_b=free_b,
        final_pool=final_pool,
        side_total_a=side_a,
        side_total_b=side_b,
        actual_stake=actual_stake,
        max_allowed_stake=max_stake,
        target_side=target_side,
        payout_if_win=payout,
        net_profit_if_win=profit,
        loss_if_lose=actual_stake,
        break_even_probability=break_even,
        estimated_probability=p,
        expected_net=ev,
        expected_roi=ev_roi,
        free_duelist_bonus_if_win_a=bonus_a,
        free_duelist_bonus_if_win_b=bonus_b,
        notes=tuple(notes),
    )
