#include <bits/stdc++.h>
using namespace std;

const int MOD = 1e9 + 7;

vector<int> ways(vector<int> nvalues) {
    int maxN = *max_element(nvalues.begin(), nvalues.end());

    vector<long long> dp(maxN + 1);

    dp[1] = 2;
    if (maxN >= 2) dp[2] = 9;

    for (int i = 3; i <= maxN; i++) {
        dp[i] = (4LL * dp[i-1] - dp[i-2]) % MOD;
        if (dp[i] < 0) dp[i] += MOD;
    }

    vector<int> ans;
    for (int n : nvalues) {
        ans.push_back(dp[n]);
    }

    return ans;
}

int main() {
    int n;
    cin >> n;

    vector<int> nvalues(n);
    for (int i = 0; i < n; i++) {
        cin >> nvalues[i];
    }

    vector<int> result = ways(nvalues);

    for (int x : result) {
        cout << x << endl;
    }

    return 0;
}