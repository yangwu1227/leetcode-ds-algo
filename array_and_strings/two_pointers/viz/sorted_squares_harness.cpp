// sorted_squares_harness.cpp
// Differential test harness: reads one input array per stdin line and prints sortedSquares per line
#include "../c++/sorted_squares/sorted_squares.hpp"
#include <cstddef>
#include <iostream>
#include <sstream>
#include <string>
#include <vector>

int main()
{
    std::string line;
    while (std::getline(std::cin, line))
    {
        std::istringstream stream(line);
        std::vector<int> nums;
        int value;
        while (stream >> value)
        {
            nums.push_back(value);
        }
        const std::vector<int> result = sortedSquares(nums);
        for (std::size_t k = 0; k < result.size(); ++k)
        {
            std::cout << (k == 0 ? "" : " ") << result[k];
        }
        std::cout << '\n';
    }
    return 0;
}
