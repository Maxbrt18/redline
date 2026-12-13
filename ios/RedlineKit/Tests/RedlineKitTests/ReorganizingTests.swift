import Foundation
import Testing
@testable import RedlineKit

struct ReorganizingTests {
    private func view() throws -> Notebook.ReorganizeView {
        let url = try #require(Bundle.module.url(forResource: "reorganize", withExtension: "json", subdirectory: "Fixtures"))
        return try JSONDecoder().decode(Notebook.ReorganizeView.self, from: Data(contentsOf: url))
    }

    @Test func everyCandidateSharesTheHighestLoadOfTheAnswer() throws {
        let view = try view()
        let highest = view.variants.flatMap(\.days).map(\.load).max() ?? 0
        #expect(view.loadScale == max(highest, 1))
        #expect(view.variants.allSatisfy { $0.days.allSatisfy { $0.load <= view.loadScale } })
    }

    @Test func theReviewGetsTouchedDaysToComeAndNoHabit() throws {
        let view = try view()
        let future = try #require(view.days.first { !$0.past })
        let past = try #require(view.days.first { $0.past })
        let touched = [
            future.date: StatedDay.fresh(date: future.date, kind: .short),
            past.date: StatedDay.fresh(date: past.date, kind: .off),
        ]
        let sent = view.daysForReview(touched: touched)
        #expect(sent.map(\.date) == [future.date])
        #expect(sent.first?.kind == .short)
        #expect(view.daysForReview(touched: [:]).allSatisfy { day in
            view.days.first { $0.date == day.date }?.stated?.habit == false
        })
    }

    @Test func takingACandidateSendsTheRevisionAndChoiceItWasComputedFor() async throws {
        let transport = StubTransport(body: Data(#"{"status": "ok", "revision": 4}"#.utf8))
        let client = NotebookClient(server: try Server(host: "coach.example.org"), device: "d3v1ce", transport: transport)
        let day = StatedDay.fresh(date: "2030-01-10", kind: .short)
        let revision = try await client.takeVariant("2030-W02", days: [day], revision: 3, choice: 1)
        #expect(revision == 4)
        let request = try #require(await transport.requests.first)
        let body = try JSONDecoder().decode([String: JSONValue].self, from: try #require(request.httpBody))
        #expect(body["revision"] == .number(3))
        #expect(body["choice"] == .number(1))
        #expect(body["week"] == .string("2030-W02"))
    }
}
