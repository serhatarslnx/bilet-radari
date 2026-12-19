"""Geçici tanı: fli (Google Flights iç API) GitHub sunucusundan çalışıyor mu, valizli fiyat veriyor mu?"""
import time
import traceback

from fli.models import Airport, BagsFilter, FlightSearchFilters, FlightSegment, MaxStops, PassengerInfo, SeatType, SortBy
from fli.models.google_flights.dates import DateSearchFilters
from fli.search import SearchDates, SearchFlights


def seg(o, d, dt):
    return FlightSegment(departure_airport=[[Airport[o], 0]], arrival_airport=[[Airport[d], 0]], travel_date=dt)


for o, d, dt, bags in [("ESB", "BUD", "2027-03-04", 1), ("ESB", "BUD", "2027-03-04", 0), ("BUD", "IST", "2027-03-10", 1),
                       ("PRG", "IST", "2027-03-12", 1), ("ESB", "PRG", "2027-05-15", 1)]:
    t0 = time.time()
    try:
        f = FlightSearchFilters(passenger_info=PassengerInfo(adults=1), flight_segments=[seg(o, d, dt)],
                                seat_type=SeatType.ECONOMY, stops=MaxStops.ANY, sort_by=SortBy.CHEAPEST,
                                bags=BagsFilter(checked_bags=bags) if bags else None)
        res = SearchFlights().search(f, currency="TRY", language="en-US") or []
        ok = [r for r in res if r.price]
        best = min(ok, key=lambda r: r.price) if ok else None
        desc = ""
        if best:
            l0, l1 = best.legs[0], best.legs[-1]
            desc = (f"{best.price} {best.currency} {l0.airline.name}{l0.flight_number} {l0.departure_datetime:%H:%M}"
                    f"→{l1.arrival_datetime:%H:%M} durak={best.stops} süre={best.duration}")
        print(f">>> uçuş {o}-{d} {dt} valiz={bags}: {len(res)} sonuç, en ucuz {desc} ({time.time() - t0:.1f}s)")
    except Exception as e:  # noqa: BLE001
        print(f">>> uçuş {o}-{d} {dt} valiz={bags}: HATA {type(e).__name__}: {e} | {traceback.format_exc().splitlines()[-3][:150]}")

for bags in (1, 0):
    t0 = time.time()
    try:
        f = DateSearchFilters(passenger_info=PassengerInfo(adults=1), flight_segments=[seg("ESB", "BUD", "2027-03-04")],
                              from_date="2027-03-01", to_date="2027-03-14", seat_type=SeatType.ECONOMY,
                              bags=BagsFilter(checked_bags=bags) if bags else None)
        res = SearchDates().search(f, currency="TRY", language="en-US") or []
        print(f">>> takvim ESB-BUD valiz={bags}: {len(res)} gün: " + ", ".join(f"{r.date[0]:%d.%m}={r.price:.0f}" for r in res[:14]) + f" ({time.time() - t0:.1f}s)")
    except Exception as e:  # noqa: BLE001
        print(f">>> takvim valiz={bags}: HATA {type(e).__name__}: {e}")
