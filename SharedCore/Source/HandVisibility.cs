namespace SharedFigureRuntime;

// A species chooses a resting style. Live animation owners determine whether
// the current figure needs its hands submitted.
internal static class HandVisibility {
 internal static bool ShouldSubmit(bool hidesIdleHands,bool actionRequiresHands)=>
  !hidesIdleHands||actionRequiresHands;
}
