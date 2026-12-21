import java.sql.Connection;
import java.sql.PreparedStatement;
import java.sql.SQLException;

final class ParameterizedQuery {
    static void lookUp(Connection connection, String account) throws SQLException {
        try (PreparedStatement statement = connection.prepareStatement(
                "SELECT id FROM accounts WHERE name = ?")) {
            statement.setString(1, account);
            statement.executeQuery();
        }
    }
}
