"""Generate shareable archive charts from the public price dataset."""

import argparse
import json
from collections import defaultdict
from datetime import date, datetime, time, timedelta
from pathlib import Path
from statistics import mean
from zoneinfo import ZoneInfo

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D

DOCS = Path(__file__).resolve().parents[1] / "docs"
LONDON = ZoneInfo("Europe/London")
DIRECTIONS = ("import", "export")
TEAL, ORANGE = "#097B72", "#AC5315"
INK, MUTED = "#182C34", "#4F636D"


def midnight(day):
    return int(datetime.combine(day, time.min, LONDON).timestamp())


def complete_days(data):
    grouped = {channel: defaultdict(list) for channel in DIRECTIONS}
    for channel, days in grouped.items():
        for row in data["channels"][channel]:
            if row["quality"] == "history":
                days[date.fromisoformat(row["day"])].append(row)
    complete = {}
    for day in sorted(set(grouped["import"]) & set(grouped["export"])):
        starts = list(range(midnight(day), midnight(day + timedelta(days=1)), 1800))
        rows = {channel: sorted(grouped[channel][day], key=lambda row: row["start"])
                for channel in DIRECTIONS}
        if all([row["start"] for row in channel] == starts and
               all(row["end"] == row["start"] + 1800 for row in channel)
               for channel in rows.values()):
            complete[day] = rows
    return complete


def profile(days, channel):
    by_slot = [[] for _ in range(48)]
    for channels in days:
        local_slots = defaultdict(list)
        for row in channels[channel]:
            local = datetime.fromtimestamp(row["start"], LONDON)
            local_slots[local.hour * 2 + local.minute // 30].append(row["latest"])
        for slot, values in local_slots.items():
            by_slot[slot].append(mean(values))
    return [mean(values) for values in by_slot]


def figure(title, subtitle, note):
    fig, axes = plt.subplots(2, 1, figsize=(10.5, 7.5), dpi=160)
    fig.subplots_adjust(left=.105, right=.95, top=.78, bottom=.15, hspace=.46)
    fig.text(.085, .943, title, fontsize=25, weight="bold", color=INK)
    fig.text(.085, .897, subtitle, fontsize=12.5, color=MUTED)
    fig.text(.085, .077, note, fontsize=10.5, color=MUTED)
    fig.text(.085, .044, "North West England · Early Bird Booster included · Optimise Price Watch",
             fontsize=10, color=MUTED)
    for channel, ax in zip(DIRECTIONS, axes):
        ax.set_title(f"{channel.title()} prices", loc="left", weight="bold", color=INK, pad=9)
        ax.set_ylabel("p/kWh", color=MUTED)
        ax.tick_params(length=0, pad=7, labelcolor=MUTED)
        ax.spines[:].set_visible(False)
        ax.set_axisbelow(True)
        ax.grid(axis="y", color="#e0e8e7")
        ax.axhline(0, color="#91a4aa", lw=.75)
    return fig, axes


def price_trends(complete, path, period):
    first, last = min(complete), max(complete)
    dates = [first + timedelta(days=offset) for offset in range((last - first).days + 1)]
    daily = {}
    for day, channels in complete.items():
        rows = channels["import"]
        prices = [row["latest"] for row in rows]
        overnight = [row["latest"] for row in rows
                     if datetime.fromtimestamp(row["start"], LONDON).hour < 6]
        daily[day] = (mean(prices), max(prices), min(prices), mean(overnight))

    missing = float("nan")
    rolling = []
    for index in range(len(dates)):
        window = dates[max(0, index - 6):index + 1]
        rolling.append(mean(daily[day][0] for day in window)
                       if len(window) == 7 and all(day in daily for day in window)
                       else missing)

    fig, ax = plt.subplots(figsize=(10.5, 5.5), dpi=160)
    fig.subplots_adjust(left=.10, right=.96, top=.73, bottom=.20)
    fig.text(.085, .92, "How did import prices change?", fontsize=25, weight="bold", color=INK)
    fig.text(.085, .86, f"E.ON Next Optimise · {period}", fontsize=12.5, color=MUTED)
    for column, label, color, style in (
        (1, "Daily high", ORANGE, "-"),
        (2, "Daily low", "#694A94", ":"),
        (3, "Off-peak average", TEAL, "--"),
    ):
        values = [daily[day][column] if day in daily else missing for day in dates]
        ax.plot(dates, values, label=label, color=color, linestyle=style, lw=1.8)
    ax.plot(dates, rolling, label="7-day rolling average", color=INK, lw=2.6)
    fig.legend(loc="upper left", bbox_to_anchor=(.079, .834), ncol=4, frameon=False, fontsize=10)
    ax.set_ylabel("p/kWh", color=MUTED)
    ax.tick_params(length=0, pad=7, labelcolor=MUTED)
    ax.spines[:].set_visible(False)
    ax.set_axisbelow(True)
    ax.grid(axis="y", color="#e0e8e7")
    ax.axhline(0, color="#91a4aa", lw=.75)
    ax.set_xlim(first - timedelta(days=1), last + timedelta(days=1))
    locator = mdates.AutoDateLocator(minticks=4, maxticks=9)
    ax.xaxis.set_major_locator(locator)
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%d %b"))
    fig.text(.085, .075, "Off-peak is 00:00–06:00 UK time. Rolling averages use seven consecutive complete days.",
             fontsize=10, color=MUTED)
    fig.text(.085, .035, "North West England · Early Bird Booster included · Optimise Price Watch",
             fontsize=10, color=MUTED)
    fig.savefig(path / "optimise-import-price-trends.png")
    plt.close(fig)


def slot_time(slot):
    return f"{slot // 2:02d}:{slot % 2 * 30:02d}"


def update_summary(path, dates, import_extremes, import_max):
    first, last = dates[0], dates[-1]
    first_month = first.strftime("%B" if first.year == last.year else "%B %Y")
    period = f"{first.day} {first_month} to {last.day} {last:%B %Y}"

    def describe(extreme):
        slot, price = extreme
        return f"{slot_time(slot)}–{slot_time(slot + 1)} ({price:.1f}p/kWh)"

    weekday_low, weekday_high = import_extremes[False]
    weekend_low, weekend_high = import_extremes[True]
    summary = (
        f"<p>I have a full set of prices for {len(dates)} days from {period}. "
        f"On an average weekday, buying from the grid was cheapest at {describe(weekday_low)} "
        f"and most expensive at {describe(weekday_high)}. At weekends, the cheapest time was "
        f"{describe(weekend_low)} and the most expensive was {describe(weekend_high)}. "
        f"The highest import price I recorded was {import_max:g}p/kWh.</p>"
    )
    start, end = "<!-- archive-summary:start -->", "<!-- archive-summary:end -->"
    before, section = path.read_text(encoding="utf-8").split(start, 1)
    _, after = section.split(end, 1)
    path.write_text(f"{before}{start}\n      {summary}\n      {end}{after}", encoding="utf-8", newline="\n")


def build_charts(docs):
    data = json.loads((docs / "data" / "north-west.json").read_text(encoding="utf-8"))
    complete = complete_days(data)
    dates = list(complete)
    period = f"{dates[0]:%d %b}–{dates[-1]:%d %b %Y} · {len(dates)} complete days"
    path = docs / "charts"
    path.mkdir(exist_ok=True)
    price_trends(complete, path, period)

    fig, axes = figure("How far did prices move each day?",
                       f"E.ON Next Optimise · {period}",
                       "Each bar spans the lowest and highest observed half-hour. Shading marks weekends.")
    maxima = {}
    for channel, ax, color in zip(DIRECTIONS, axes, (TEAL, ORANGE)):
        prices = [[row["latest"] for row in complete[day][channel]] for day in dates]
        for day in dates:
            if day.weekday() == 5:
                ax.axvspan(mdates.date2num(day) - .5, mdates.date2num(day) + 1.5,
                           color="#edf3f3", zorder=0)
        lows, highs = list(map(min, prices)), list(map(max, prices))
        maxima[channel] = max(highs)
        ax.vlines(dates, lows, highs, color=color, lw=2.5, alpha=.8)
        ax.scatter(dates, lows, s=12, color=color)
        ax.scatter(dates, highs, s=12, color=color)
        ax.set_xlim(mdates.date2num(dates[0]) - 1, mdates.date2num(dates[-1]) + 1)
        ax.xaxis.set_major_locator(mdates.AutoDateLocator(minticks=4, maxticks=9))
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%d %b"))
        print(channel, "historical min/max:", min(lows), maxima[channel],
              "days with a negative slot:", sum(value < 0 for value in lows))
    fig.savefig(path / "optimise-daily-price-range.png")
    plt.close(fig)

    fig, axes = figure("When were prices usually lowest?",
                       f"E.ON Next Optimise · {period} · UK local time",
                       "Each day counts once. The repeated autumn clock-change slots are averaged within that day.")
    handles = []
    import_extremes = {}
    for weekend, color in ((False, TEAL), (True, ORANGE)):
        group = [rows for day, rows in complete.items() if (day.weekday() >= 5) == weekend]
        label = "Weekends" if weekend else "Weekdays"
        handles.append(Line2D([0], [0], color=color, lw=2.5, label=f"{label} · {len(group)} days"))
        for channel, ax in zip(DIRECTIONS, axes):
            values = profile(group, channel)
            ax.stairs(values, [i / 2 for i in range(49)], baseline=None, color=color, lw=2.2)
            low = min(range(48), key=values.__getitem__)
            high = max(range(48), key=values.__getitem__)
            if channel == "import":
                import_extremes[weekend] = ((low, values[low]), (high, values[high]))
            print(label, channel, "low / high:", [(slot_time(i), round(values[i], 2))
                                                   for i in (low, high)])
            ax.set_xlim(0, 24)
            ax.set_xticks(range(0, 25, 3), [f"{h:02d}:00" for h in range(0, 25, 3)])
    fig.legend(handles=handles, loc="upper left", bbox_to_anchor=(.079, .872),
               ncol=2, frameon=False, fontsize=11)
    fig.savefig(path / "optimise-weekday-weekend-profile.png")
    plt.close(fig)
    update_summary(docs / "index.html", dates, import_extremes, maxima["import"])
    print(period)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--docs", type=Path, default=DOCS)
    build_charts(parser.parse_args().docs)
