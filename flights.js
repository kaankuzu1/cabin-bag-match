// The demo flights: what the first page says, and what to look at while one is playing (from this second on).
export const FLIGHTS = [
  { name: "first", title: "Flight 1", picture: "A passenger with a black suitcase and a red backpack at the ticket check",
    text: "Eight passengers and eight cabin bags, 100 seconds. Two people have the same black suitcase, and one suitcase changes hands on the way to the aircraft.",
    leaving: "p7", hints: [
      [0, "Left: the ticket check. Right: the aircraft door. Outlines appear as the system finds people and bags."],
      [5, "A ticket was scanned, so this passenger now has a name. The line shows whose bag it is."],
      [12, "This passenger has two bags: a black suitcase and a red backpack."],
      [21, "The first passengers reach the aircraft door. They are recognised by their clothes and bags, not by their faces."],
      [27, "Two people arrive side by side. The system has to work out who carries which bag."],
      [45, "Two passengers with the same black suitcase, one after the other."],
      [57, "They look alike at the door, too. When the system isn't sure, it doesn't guess: it asks crew with “Please check”."],
      [68, "Watch the green suitcase. It is scanned with one passenger…"],
      [91, "…and comes aboard with another. Crew are asked whose it is."]] },
  { name: "second", title: "Flight 2", picture: "Two passengers side by side at the ticket check, one with a green suitcase and one with a backpack",
    text: "Six passengers and five cabin bags, 64 seconds. Another boarding with other people and bags, and two identical grey suitcases.",
    leaving: "p1", hints: [
      [0, "Left: the ticket check. Right: the aircraft door. Outlines appear as the system finds people and bags."],
      [5, "A ticket was scanned, so this passenger now has a name. The line shows whose bag it is."],
      [12, "Watch the black suitcase. It was scanned with the first passenger…"],
      [28, "…and comes aboard with the second. Crew are asked whose it is."],
      [31, "Seats turn blue when someone is aboard. Each mark is one bag. You can already choose a seat."],
      [42, "Two passengers with identical grey suitcases."],
      [53, "When the system isn't sure, it doesn't guess: it asks crew with “Please check”."]] },
];
