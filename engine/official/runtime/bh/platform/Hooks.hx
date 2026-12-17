package bh.platform;

class Hooks {
    public static final gameCreated = new Hook("gameCreated");
    public static final gameStateChanging = new Hook("gameStateChanging");
    public static final matchStarted = new Hook("matchStarted");
    public static final matchEnded = new Hook("matchEnded");
    public static final settingsAttached = new Hook("settingsAttached");
    public static final stringsLoaded = new Hook("stringsLoaded");
    public static final screenCreated = new Hook("screenCreated");
    public static final keyDown = new Hook("keyDown");
    public static final inputSampling = new Hook("inputSampling");
    public static final inputSampled = new Hook("inputSampled");
    public static final simulationFrame = new Hook("simulationFrame");
    public static final frameStarting = new Hook("frameStarting");
    public static final trainingMenuBuilt = new Hook("trainingMenuBuilt");
    public static final trainingRowState = new Hook("trainingRowState");
    public static final trainingRowValue = new Hook("trainingRowValue");
    public static final trainingRowChange = new Hook("trainingRowChange");
    public static final trainingStarting = new Hook("trainingStarting");
    public static final trainingRowChanged = new Hook("trainingRowChanged");
    public static final rankedPreviewShown = new Hook("rankedPreviewShown");
    public static final rankedPreviewCleared = new Hook("rankedPreviewCleared");
    public static final pauseMenuPausing = new Hook("pauseMenuPausing");
    public static final beforeSimulation = new Hook("beforeSimulation");
    public static final inputsFlushed = new Hook("inputsFlushed");
    public static final dropdownBuilt = new Hook("dropdownBuilt");
    public static final uiInput = new Hook("uiInput");
    public static final rollback = new Hook("rollback");
}
