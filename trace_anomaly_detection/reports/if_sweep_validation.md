# IF threshold sweep (validation only)

v2-style sweep (raw scores, no post-processing), for comparison. The all-IF detector is chosen in tune_validation.md.

`allowed` is the number of false alarms permitted per entity type over 11.2 normal hours. 10 was the original setting (at most 1/h); picker IF now uses 2. 0 sets the threshold at the highest normal validation score, so its 0 FA/h is by construction and is not an estimate of the rate on new data.

## IF alone, per entity type

| entity   | fault       | allowed   | threshold   | FA/h   | detected   | median lat   | p90 lat   | precision   | recall   | F1    |
|:---------|:------------|:----------|:------------|:-------|:-----------|:-------------|:----------|:------------|:---------|:------|
| fleet    | deadlock    | 10        | 0.705       | 0.896  | 25/25      | 18.000       | 24.240    | 0.553       | 1.000    | 0.712 |
| fleet    | deadlock    | 7         | 0.712       | 0.627  | 25/25      | 19.900       | 25.820    | 0.599       | 1.000    | 0.749 |
| fleet    | deadlock    | 5         | 0.717       | 0.448  | 25/25      | 22.000       | 26.240    | 0.640       | 1.000    | 0.780 |
| fleet    | deadlock    | 3         | 0.739       | 0.269  | 25/25      | 25.700       | 30.520    | 0.780       | 1.000    | 0.877 |
| fleet    | deadlock    | 2         | 0.741       | 0.179  | 25/25      | 25.900       | 30.840    | 0.797       | 1.000    | 0.887 |
| fleet    | deadlock    | 1         | 0.775       | 0.090  | 25/25      | 32.500       | 40.180    | 0.960       | 0.821    | 0.885 |
| fleet    | deadlock    | 0         | 0.800       | 0.000  | 0/25       | -            | -         | -           | 0.000    | 0.000 |
| fleet    | vacuum_leak | 10        | 0.705       | 0.896  | 6/50       | 168.000      | 221.000   | 0.056       | 0.023    | 0.033 |
| fleet    | vacuum_leak | 7         | 0.712       | 0.627  | 5/50       | 159.000      | 226.000   | 0.053       | 0.018    | 0.027 |
| fleet    | vacuum_leak | 5         | 0.717       | 0.448  | 4/50       | 140.500      | 219.900   | 0.057       | 0.017    | 0.026 |
| fleet    | vacuum_leak | 3         | 0.739       | 0.269  | 2/50       | 121.000      | 151.400   | 0.089       | 0.013    | 0.023 |
| fleet    | vacuum_leak | 2         | 0.741       | 0.179  | 2/50       | 121.000      | 151.400   | 0.086       | 0.012    | 0.021 |
| fleet    | vacuum_leak | 1         | 0.775       | 0.090  | 0/50       | -            | -         | 0.000       | 0.000    | 0.000 |
| fleet    | vacuum_leak | 0         | 0.800       | 0.000  | 0/50       | -            | -         | -           | 0.000    | 0.000 |
| agv      | deadlock    | 10        | 0.701       | 0.896  | 25/25      | 26.000       | 31.600    | 0.851       | 1.000    | 0.919 |
| agv      | deadlock    | 7         | 0.703       | 0.627  | 25/25      | 26.000       | 31.600    | 0.872       | 1.000    | 0.932 |
| agv      | deadlock    | 5         | 0.705       | 0.448  | 25/25      | 26.000       | 31.600    | 0.884       | 1.000    | 0.938 |
| agv      | deadlock    | 3         | 0.719       | 0.269  | 25/25      | 27.800       | 33.300    | 0.959       | 0.942    | 0.950 |
| agv      | deadlock    | 2         | 0.727       | 0.179  | 25/25      | 30.600       | 40.200    | 0.979       | 0.701    | 0.817 |
| agv      | deadlock    | 1         | 0.727       | 0.090  | 25/25      | 30.600       | 40.200    | 0.981       | 0.696    | 0.814 |
| agv      | deadlock    | 0         | 0.729       | 0.000  | 25/25      | 32.000       | 51.600    | 0.982       | 0.632    | 0.769 |
| picker   | vacuum_leak | 10        | 0.706       | 0.896  | 49/50      | 41.000       | 96.200    | 0.793       | 0.692    | 0.739 |
| picker   | vacuum_leak | 7         | 0.708       | 0.627  | 48/50      | 43.500       | 96.800    | 0.811       | 0.688    | 0.745 |
| picker   | vacuum_leak | 5         | 0.714       | 0.448  | 48/50      | 44.500       | 108.600   | 0.840       | 0.662    | 0.740 |
| picker   | vacuum_leak | 3         | 0.718       | 0.269  | 48/50      | 44.500       | 108.600   | 0.861       | 0.652    | 0.742 |
| picker   | vacuum_leak | 2         | 0.720       | 0.179  | 47/50      | 44.000       | 97.800    | 0.866       | 0.638    | 0.735 |
| picker   | vacuum_leak | 1         | 0.746       | 0.090  | 44/50      | 50.500       | 96.700    | 0.944       | 0.511    | 0.663 |
| picker   | vacuum_leak | 0         | 0.755       | 0.000  | 43/50      | 51.000       | 104.800   | 0.959       | 0.476    | 0.636 |

## Whole system

| detector   | IF on            | allowed each   | deadlocks   | leaks   | mild leaks   | FA/h   | deadlock median   | leak median   | leak p90   |
|:-----------|:-----------------|:---------------|:------------|:--------|:-------------|:-------|:------------------|:--------------|:-----------|
| rules      | -                | -              | 25          | 49      | 29/30        | 2.60   | 17.00             | 41.00         | 78.20      |
| IF only    | fleet+agv+picker | 10             | 25          | 49      | 29/30        | 2.69   | 18.00             | 41.00         | 96.20      |
| rules + IF | fleet+agv+picker | 10             | 25          | 49      | 29/30        | 4.03   | 17.00             | 40.00         | 75.80      |
| IF only    | fleet+agv+picker | 7              | 25          | 48      | 28/30        | 1.88   | 19.90             | 43.50         | 96.80      |
| rules + IF | fleet+agv+picker | 7              | 25          | 49      | 29/30        | 3.49   | 17.00             | 40.00         | 75.80      |
| IF only    | fleet+agv+picker | 5              | 25          | 48      | 28/30        | 1.34   | 22.00             | 44.50         | 108.60     |
| rules + IF | fleet+agv+picker | 5              | 25          | 49      | 29/30        | 3.31   | 17.00             | 40.00         | 75.80      |
| IF only    | fleet+agv+picker | 3              | 25          | 48      | 28/30        | 0.81   | 25.70             | 44.50         | 108.60     |
| rules + IF | fleet+agv+picker | 3              | 25          | 49      | 29/30        | 2.96   | 17.00             | 40.00         | 75.80      |
| IF only    | fleet+agv+picker | 2              | 25          | 47      | 27/30        | 0.54   | 25.90             | 44.00         | 97.80      |
| rules + IF | fleet+agv+picker | 2              | 25          | 49      | 29/30        | 2.87   | 17.00             | 40.00         | 75.80      |
| IF only    | fleet+agv+picker | 1              | 25          | 44      | 24/30        | 0.27   | 29.90             | 50.50         | 96.70      |
| rules + IF | fleet+agv+picker | 1              | 25          | 49      | 29/30        | 2.69   | 17.00             | 40.00         | 78.20      |
| IF only    | fleet+agv+picker | 0              | 25          | 43      | 23/30        | 0.00   | 32.00             | 51.00         | 104.80     |
| rules + IF | fleet+agv+picker | 0              | 25          | 49      | 29/30        | 2.60   | 17.00             | 40.00         | 78.20      |
| IF only    | fleet+picker     | 10             | 25          | 49      | 29/30        | 1.79   | 18.00             | 41.00         | 96.20      |
| rules + IF | fleet+picker     | 10             | 25          | 49      | 29/30        | 3.13   | 17.00             | 40.00         | 75.80      |
| IF only    | fleet+picker     | 7              | 25          | 48      | 28/30        | 1.25   | 19.90             | 43.50         | 96.80      |
| rules + IF | fleet+picker     | 7              | 25          | 49      | 29/30        | 2.87   | 17.00             | 40.00         | 75.80      |
| IF only    | fleet+picker     | 5              | 25          | 48      | 28/30        | 0.90   | 22.00             | 44.50         | 108.60     |
| rules + IF | fleet+picker     | 5              | 25          | 49      | 29/30        | 2.87   | 17.00             | 40.00         | 75.80      |
| IF only    | fleet+picker     | 3              | 25          | 48      | 28/30        | 0.54   | 25.70             | 44.50         | 108.60     |
| rules + IF | fleet+picker     | 3              | 25          | 49      | 29/30        | 2.69   | 17.00             | 40.00         | 75.80      |
| IF only    | fleet+picker     | 2              | 25          | 47      | 27/30        | 0.36   | 25.90             | 44.00         | 97.80      |
| rules + IF | fleet+picker     | 2              | 25          | 49      | 29/30        | 2.69   | 17.00             | 40.00         | 75.80      |
| IF only    | fleet+picker     | 1              | 25          | 44      | 24/30        | 0.18   | 32.50             | 50.50         | 96.70      |
| rules + IF | fleet+picker     | 1              | 25          | 49      | 29/30        | 2.60   | 17.00             | 40.00         | 78.20      |
| IF only    | fleet+picker     | 0              | 0           | 43      | 23/30        | 0.00   | -                 | 51.00         | 104.80     |
| rules + IF | fleet+picker     | 0              | 25          | 49      | 29/30        | 2.60   | 17.00             | 40.00         | 78.20      |
| rules + IF | picker           | 10             | 25          | 49      | 29/30        | 2.96   | 17.00             | 40.00         | 75.80      |
| rules + IF | picker           | 7              | 25          | 49      | 29/30        | 2.69   | 17.00             | 40.00         | 75.80      |
| rules + IF | picker           | 5              | 25          | 49      | 29/30        | 2.69   | 17.00             | 40.00         | 75.80      |
| rules + IF | picker           | 3              | 25          | 49      | 29/30        | 2.69   | 17.00             | 40.00         | 75.80      |
| rules + IF | picker           | 2              | 25          | 49      | 29/30        | 2.69   | 17.00             | 40.00         | 75.80      |
| rules + IF | picker           | 1              | 25          | 49      | 29/30        | 2.60   | 17.00             | 40.00         | 78.20      |
| rules + IF | picker           | 0              | 25          | 49      | 29/30        | 2.60   | 17.00             | 40.00         | 78.20      |

