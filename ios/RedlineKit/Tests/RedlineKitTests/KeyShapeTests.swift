import Foundation
import Testing
@testable import RedlineKit

struct KeyShapeTests {
    private func key(reps: Int? = nil, seconds: Int? = nil, recovery: Int? = nil,
                     blocks: [Notebook.PlanBlock]? = nil) -> Notebook.PlanKey {
        Notebook.PlanKey(position: 1, workout: "threshold", role: .key, reps: reps,
                         repSeconds: seconds, recoverySeconds: recovery, blocks: blocks)
    }

    @Test func aDoseIsItsRepetitionsWithNoRecoveryAfterTheLast() {
        #expect(key(reps: 3, seconds: 600, recovery: 60).bars == [
            .init(work: 600, recovery: 60), .init(work: 600, recovery: 60),
            .init(work: 600, recovery: 0)])
    }

    @Test func blocksRunEachSegmentInOrderAndAMetreStretchAtItsPace() {
        let ladder = [
            Notebook.PlanBlock(repeat: 1, segments: [Notebook.PlanSegment(
                domain: .byDuration, seconds: 480,
                recovery: Notebook.PlanRecovery(kind: .jog, seconds: 120))]),
            Notebook.PlanBlock(repeat: 2, segments: [Notebook.PlanSegment(
                domain: .effortHalf, metres: 1000, paceS: [270, 250],
                recovery: Notebook.PlanRecovery(kind: .float, metres: 1000))]),
        ]
        #expect(key(blocks: ladder).bars == [
            .init(work: 480, recovery: 120), .init(work: 260, recovery: 300),
            .init(work: 260, recovery: 0)])
    }

    @Test func noDoseAndNoBlocksDrawNothing() {
        #expect(key().bars.isEmpty)
    }
}
