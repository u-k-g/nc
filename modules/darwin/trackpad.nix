{ ... }:

{
  system.defaults = {
    trackpad = {
      Clicking = false;
      Dragging = false;
    };

    # Pin the trackpad tracking speed. Without this the WindowServer falls back
    # to com.apple.mouse.scaling (1.5) for the trackpad after a restart.
    NSGlobalDomain."com.apple.trackpad.scaling" = 0.6875;
  };
}
