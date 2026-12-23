package support;

public final class Keys {
    public static String side(String value) {
        return value == null ? "1" : "2";
    }

    public static String escaped(String value) {
        return value;
    }

    public static String unsafeRaw(String value) {
        if (value == null) {
            return "0";
        }
        return "1";
    }

    public static String number(String value) {
        return String.valueOf(Integer.parseInt(value));
    }
}
