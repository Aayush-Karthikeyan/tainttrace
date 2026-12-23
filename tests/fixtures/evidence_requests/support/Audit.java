package support;

public final class Audit {
    private static int count;

    public static void note(String value) {
        count++;
    }
}
