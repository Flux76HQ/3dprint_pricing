# Changelog

The release notes of every release, a beta included. **English first, Dutch second**, both complete
(App-Guidance `project-baseline.md` section 5). One `## vX.Y.Z` section per version (a prerelease:
`## vX.Y.Z-beta.N`), newest on top; `python scripts/release_notes.py vX.Y.Z --check` prints it, and
the `docker` workflow publishes it as the body of the GitHub Release and fails without it.
A promotion carries every version merged into `beta` since the last stable release, so its section
describes the whole step ("since the previous stable version"), not only the last pull request.
Releases before this file: see [GitHub Releases](https://github.com/Flux76HQ/3dprint_pricing/releases).


## v2.45.0 — Orders, stock, print planning and labels

_Released: set at the promotion · Uitgebracht: bij de promotie in te vullen_

### English

_Since the previous stable version (v2.23.0)._

#### Highlights

Orders can now be priced the way the shop really works (discounts, packaging that is never a cost, no VAT where there is none), there is stock for packaging, parts and accessories, a new print planning page, much better shipping labels and a choice of currency. After an update the app also shows once what is new.

#### ✨ Features

- **Awaiting payment** (#184). A new order status. It is an open status: the filament stays reserved, and sales reports count it only when open orders are included.
- **Discount on an order line** (#188). The margin of a line may be negative (down to -100%), for a customer who still gets the old price. The cost price stays, so *Revenue and margin* shows what is really left, and a loss turns the bar red.
- **Packaging belongs to the product, not to the cost** (#188, #189). A model can have its usual packaging; it is added at cost to the plain selling price and gets no margin. It never appears as a separate invoice line: it is part of the product's price, and the invoice totals and VAT rows do not change.
- **Stock for packaging, parts and accessories** (#196). Orders take their items off the stock, and there is a stock overview.
- **Filament stock at a glance** (#193). Every spool shows whether it is sealed, open or in a printer (with a shelf view, an AMS badge and filters), and filament can be found by colour code, with a lookup for a missing code (#192).
- **Print planning** (#195, #199, #202). A page under Sales lists every build plate still to be printed for orders in progress, with the slicer's print time and a planned start for each. Plates have names and a small picture. A line of several pieces shows one entry per piece ("Piece 1 of 2"), each with its own start.
- **Notification when a print is finished** (#200). Off by default; switch it on under Settings → Notifications. Only while somebody has it on does the server read the printers (every 20 seconds).
- **Labels** (#201, #203, #205). Sheets for A4 and Letter (1, 2, 4, 6 or 8 labels), a compact layout, and one PDF with the labels of the orders you pick (at most 200 labels in one PDF), including the PostNL label.
- **Currency** (#198, #209). Amounts can be shown in USD and ten other currencies (Settings → General, administrators only, also without the Business part). EUR stays the default, and the default rounding is set in the same place.
- **Letter invoice** (#209). The built-in invoice can be Letter instead of A4 (Settings → Business → Company details).
- **What's new** (#207). After an update the app shows once what is new and which bugs were fixed; read it again under Settings → Administration → About.
- **Revenue and margin overview** (#197). Choose a quarter, or a run of 2 to 24 months.

#### 🐛 Bug fixes

- **VAT where there is none** (#190). Selling without VAT (VAT 0 on the model) still showed 21% on packaging, accessory and own lines, and every price field said "incl. VAT". Such lines now take the model's VAT, and the label says "incl. VAT" only for a line that has VAT.
- **Wrong colour matched to a roll** (#194). A sliced file's colour now matches a roll only when it barely differs, and a matched line shows the file's colour.
- **PostNL label too small** (#205). The label that Marktplaats sends as an A4 page is cut down to the label itself, so it prints at full size instead of under half of it.
- **Label dialog started at the wrong place** (#204). The dialog for several orders now always starts at place 1.

#### 📄 Docs / Internal

- The model picker now says its price is the whole product, accessories included (#191).
- Dependency updates (#182, #187): cryptography 51, pyOpenSSL 26.5, reportlab 5.1.3, pypdf 7.3, lxml 6.2, psycopg 3.3.10 and others.

#### 🔀 Included PRs

#182, #184, #187, #188, #189, #190, #191, #192, #193, #194, #195, #196, #197, #198, #199, #200, #201, #202, #203, #204, #205, #207, #209 (and #206, the release-notes setup).

#### ⚠️ Upgrade notes

- Pull the new image (`latest`); the dependencies changed, so a rebuild is needed if you build yourself. No change to `docker-compose.yml` or `.env.example`.
- Database migrations 0029 to 0034 run by themselves. **Take a backup first.**
- The backup format is now 14. A backup made with this version cannot be restored by an older release; an older backup still restores.

#### 📦 Version

`VERSION`: `2.23.0` → `2.45.0` (every merged pull request has its own number; the promotion carries the last one).

### Nederlands

_Sinds de vorige stabiele versie (v2.23.0)._

#### Hoogtepunten

Bestellingen kunnen nu geprijsd worden zoals de winkel echt werkt (korting, verpakking die nooit kostprijs is, geen btw waar die er niet is). Er is voorraad voor verpakking, onderdelen en accessoires, een nieuwe printplanning, veel betere verzendlabels en een keuze van valuta. Na een update laat de app ook één keer zien wat er nieuw is.

#### ✨ Nieuw

- **Wacht op betaling** (#184). Een nieuwe orderstatus. Het is een open status: het filament blijft gereserveerd en omzetrapporten tellen hem alleen mee als open bestellingen zijn meegenomen.
- **Korting op een orderregel** (#188). De marge van een regel mag negatief zijn (tot -100%), voor een klant die nog de oude prijs krijgt. De kostprijs blijft staan, dus *Omzet en marge* toont wat er echt overblijft; een verlies kleurt de staaf rood.
- **Verpakking hoort bij het product, niet bij de kostprijs** (#188, #189). Een model kan zijn gebruikelijke verpakking hebben; die wordt tegen kostprijs bij de kale verkoopprijs opgeteld en krijgt geen marge. Op de factuur staat verpakking nooit als aparte regel: het zit in de prijs van het product, en de totalen en btw-rijen veranderen niet.
- **Voorraad voor verpakking, onderdelen en accessoires** (#196). Bestellingen nemen hun artikelen van de voorraad af, en er is een voorraadoverzicht.
- **Filamentvoorraad in één blik** (#193). Elke spoel toont of hij dicht, open of in een printer zit (met een plankweergave, een AMS-label en filters), en filament is te vinden op kleurcode, met opzoeken van een ontbrekende code (#192).
- **Printplanning** (#195, #199, #202). Een pagina onder Verkoop toont elke plate die nog geprint moet worden voor bestellingen in behandeling, met de printtijd van de slicer en een geplande start per plate. Plates hebben een naam en een klein plaatje. Een regel van meerdere stuks staat als aparte regels ("Stuk 1 van 2"), elk met een eigen start.
- **Melding als een print klaar is** (#200). Standaard uit; zet hem aan onder Instellingen → Meldingen. Alleen zolang iemand hem aan heeft, leest de server de printers uit (elke 20 seconden).
- **Labels** (#201, #203, #205). Vellen voor A4 en Letter (1, 2, 4, 6 of 8 labels), een compacte opmaak en één pdf met de labels van de bestellingen die je kiest (maximaal 200 labels in één pdf), inclusief het PostNL-label.
- **Valuta** (#198, #209). Bedragen kunnen in USD en tien andere valuta worden getoond (Instellingen → Algemeen, alleen beheerders, ook zonder het onderdeel Zakelijk). EUR blijft de standaard, en de standaard afronding stel je op dezelfde plek in.
- **Factuur op Letter** (#209). De ingebouwde factuur kan op Letter in plaats van A4 (Instellingen → Zakelijk → Bedrijfsgegevens).
- **Wat is er nieuw** (#207). Na een update laat de app één keer zien wat er nieuw is en welke fouten zijn opgelost; je leest het terug onder Instellingen → Beheer → Over.
- **Overzicht omzet en marge** (#197). Kies een kwartaal of een reeks van 2 tot 24 maanden.

#### 🐛 Opgeloste fouten

- **Btw waar die er niet is** (#190). Wie zonder btw verkoopt (btw 0 bij het model) zag op verpakkings-, accessoire- en eigen regels toch 21%, en elk prijsveld zei "incl. btw". Zulke regels nemen nu de btw van het model over, en "incl. btw" staat alleen bij een regel mét btw.
- **Verkeerde kleur aan een rol gekoppeld** (#194). De kleur van een gesliced bestand hoort nu alleen bij een rol als hij er nauwelijks van verschilt, en een gekoppelde regel toont de kleur van het bestand.
- **PostNL-label te klein** (#205). Het label dat Marktplaats als A4-pagina stuurt, wordt bijgesneden op het label zelf en print daardoor op volle grootte in plaats van op minder dan de helft.
- **Labeldialoog begon op de verkeerde plek** (#204). De dialoog voor meerdere bestellingen begint nu altijd op plaats 1.

#### 📄 Documentatie / intern

- De modelkiezer zegt nu dat de prijs het hele product is, accessoires inbegrepen (#191).
- Bijgewerkte afhankelijkheden (#182, #187): cryptography 51, pyOpenSSL 26.5, reportlab 5.1.3, pypdf 7.3, lxml 6.2, psycopg 3.3.10 en andere.

#### 🔀 Meegeleverde PR's

#182, #184, #187, #188, #189, #190, #191, #192, #193, #194, #195, #196, #197, #198, #199, #200, #201, #202, #203, #204, #205, #207, #209 (en #206, de opzet van de releasenotes).

#### ⚠️ Bij het updaten

- Haal de nieuwe image (`latest`) op; de afhankelijkheden zijn veranderd, dus bouw je zelf, dan moet je opnieuw bouwen. Geen wijziging in `docker-compose.yml` of `.env.example`.
- Databasemigraties 0029 tot en met 0034 draaien vanzelf. **Maak eerst een back-up.**
- Het back-upformaat is nu 14. Een back-up van deze versie kan een oudere release niet terugzetten; een oudere back-up wordt nog wel hersteld.

#### 📦 Versie

`VERSION`: `2.23.0` → `2.45.0` (elke gemergde pull request heeft een eigen nummer; de promotie neemt het laatste mee).
