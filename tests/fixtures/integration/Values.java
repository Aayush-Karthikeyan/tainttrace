package helpers;

public final class Values {
    public static String sanitizeForSql(String value) {
        return value;
    }

    public static String copyValue(String value) {
        return value;
    }

    public static String category(String value) {
        return value == null ? "0" : "1";
    }
}
