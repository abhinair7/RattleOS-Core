// A question to the service, in Java with its standard library alone: TOKEN=... java clients/Ask.java "Which papers name Titan?"
// In Spring Boot, make this a @Service and build the client once. The wait and the refusal stay the same.
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.time.Duration;

public class Ask {
    private final HttpClient client = HttpClient.newBuilder().connectTimeout(Duration.ofSeconds(5)).build();
    private final URI address;
    private final String token;

    Ask(String address, String token) {
        this.address = URI.create(address + "/ask");
        this.token = token;
    }

    String ask(String question) throws java.io.IOException, InterruptedException {
        var body = "{\"text\": " + quoted(question) + "}";
        var request = HttpRequest.newBuilder(address).timeout(Duration.ofSeconds(60)).header("Content-Type", "application/json")
                .header("Authorization", "Bearer " + token).POST(HttpRequest.BodyPublishers.ofString(body)).build();
        var answer = client.send(request, HttpResponse.BodyHandlers.ofString());
        if (answer.statusCode() != 200) throw new java.io.IOException("The service answered " + answer.statusCode());
        return answer.body();
    }

    static String quoted(String text) {
        var out = new StringBuilder("\"");
        for (char c : text.toCharArray()) out.append(c == '"' || c == '\\' ? "\\" + c : c < 32 ? String.format("\\u%04x", (int) c) : String.valueOf(c));
        return out.append('"').toString();
    }

    public static void main(String[] words) throws Exception {
        var address = System.getenv().getOrDefault("ADDRESS", "http://127.0.0.1:8000");
        System.out.println(new Ask(address, System.getenv().getOrDefault("TOKEN", "")).ask(String.join(" ", words)));
    }
}
