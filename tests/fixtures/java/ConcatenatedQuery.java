import java.sql.SQLException;
import java.sql.Statement;

final class ConcatenatedQuery {
    static void lookUp(Statement statement, String account) throws SQLException {
        statement.executeQuery("SELECT id FROM accounts WHERE name = " + account);
    }
}
